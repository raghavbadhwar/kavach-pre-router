"""Authenticated caller scope, encrypted local storage and destination enforcement."""

import base64
import hmac
import ipaddress
import json
import os
from random import Random
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from maskflow_pack_intl.surrogates import person_name_surrogate

from . import structural_packs
from .errors import GatewayError
from .observability import audit_event
from .protection import TOKEN, TOKEN_PREFIX, TextPlan, analyze_text
from .revocations import CREDENTIAL_ID, REALM, Revocations


POLICIES = frozenset({"ONPREM_ONLY", "CLOUD_ALLOWED"})
CAPABILITIES = frozenset({"submit", "review", "reveal", "operate", "advise", "delete"})
QUALIFIED_CLAIMS = frozenset({"domain", "task", "sub", "jti", "realm", "capabilities"})
FILE_RECORD_PREFIX = b"KAVACH_FILE_V1\0"
SCOPE_LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")
BASE64URL = re.compile(r"[a-zA-Z0-9_-]+")
FILE_PATH = re.compile(r"/v1/files/[a-zA-Z0-9_-]{1,128}(?:/content)?")
FILE_REFERENCE = re.compile(r"[a-zA-Z0-9_-]{1,128}")
MULTIPART_TYPE = re.compile(r"multipart/form-data; boundary=[a-zA-Z0-9_-]{1,70}")
LOCAL_ROUTES = {
    ("GET", "/v1/models"),
    ("POST", "/v1/chat/completions"),
    ("POST", "/v1/responses"),
    ("POST", "/v1/embeddings"),
    ("POST", "/v1/files"),
}
ADVISER_ROUTES = {
    "local-structured": "/api/generate",
    "local-decider": "/v1/decisions",
    "synthetic-external": "/v1/decisions",
}


@dataclass(frozen=True, slots=True)
class Scope:
    tenant: str
    matter: str
    session: str
    policy: str = "ONPREM_ONLY"
    adviser: bool = False
    synthetic: bool = False
    exp: int | None = field(default=None, compare=False, repr=False)
    domain: str | None = None
    task: str | None = None
    actor: str | None = None
    jti: str | None = field(default=None, repr=False)
    realm: str | None = field(default=None, repr=False)
    capabilities: frozenset[str] = frozenset()
    _revocations: Revocations | None = field(default=None, compare=False, repr=False)

    application: str | None = field(default=None, kw_only=True)

    @property
    def qualified(self) -> bool:
        return self.domain is not None


def _now() -> int:
    return int(time.time())


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _mac(key: bytes, value: bytes) -> bytes:
    return hmac.digest(key, value, "sha256")


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    if BASE64URL.fullmatch(value) is None:
        raise ValueError
    result = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if _b64(result) != value:
        raise ValueError
    return result


def _unique_json(pairs) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _protected_tokens(text: str) -> list[str]:
    tokens = TOKEN.findall(text)
    if text.count(TOKEN_PREFIX) != len(tokens):
        raise GatewayError(422, "invalid_vault_token")
    return list(dict.fromkeys(tokens))


def _valid_scope(scope: Scope) -> bool:
    base_valid = (
        all(isinstance(value, str) and SCOPE_LABEL.fullmatch(value)
            for value in (scope.tenant, scope.matter, scope.session))
        and (scope.application is None or isinstance(scope.application, str)
             and SCOPE_LABEL.fullmatch(scope.application))
        and isinstance(scope.policy, str)
        and scope.policy in POLICIES
        and type(scope.adviser) is bool
        and type(scope.synthetic) is bool
        and (scope.exp is None or type(scope.exp) is int and scope.exp > _now())
    )
    if not base_valid:
        return False
    if not _has_qualification(scope):
        return True
    return (
        all(isinstance(value, str) and SCOPE_LABEL.fullmatch(value)
            for value in (scope.domain, scope.task, scope.actor))
        and isinstance(scope.jti, str) and CREDENTIAL_ID.fullmatch(scope.jti) is not None
        and isinstance(scope.realm, str) and REALM.fullmatch(scope.realm) is not None
        and isinstance(scope.capabilities, frozenset) and bool(scope.capabilities)
        and scope.capabilities <= CAPABILITIES
        and not {"submit", "review"} <= scope.capabilities
        and ("delete" not in scope.capabilities or scope.capabilities == {"delete"})
        and ("advise" not in scope.capabilities or
             (scope.capabilities == {"advise"} and scope.adviser and
              scope.policy == "ONPREM_ONLY" and not scope.synthetic))
    )


def _has_qualification(scope: Scope) -> bool:
    return bool(scope.capabilities) or any(value is not None for value in (
        scope.domain, scope.task, scope.actor, scope.jti, scope.realm, scope._revocations,
    ))


def assert_active(scope: Scope) -> None:
    if not _valid_scope(scope):
        raise GatewayError(403, "scope_denied")
    if scope.qualified:
        if scope._revocations is None:
            raise GatewayError(503, "revocations_unavailable")
        if scope.exp is None:
            raise GatewayError(401, "invalid_credential")
        scope._revocations.assert_active(scope.realm, scope.jti)


def assert_claim_active(scope: Scope, jti: str, exp: int) -> None:
    """Recheck an already verified credential recorded in this realm."""
    assert_active(scope)
    if (not scope.qualified or not isinstance(jti, str) or CREDENTIAL_ID.fullmatch(jti) is None
            or type(exp) is not int or exp <= _now()):
        raise GatewayError(401, "invalid_credential")
    scope._revocations.assert_active(scope.realm, jti)


def advance_review_version(scope: Scope, identifier: str, previous: int) -> int:
    require_capability(scope, "review")
    return scope._revocations.advance_version(scope.realm, identifier, previous)


def assert_review_version(scope: Scope, identifier: str, version: int) -> None:
    require_capability(scope, "review")
    scope._revocations.assert_version(scope.realm, identifier, version)


def reserve_review_dispatch(scope: Scope, identifier: str, version: int | None = None, *,
                            reviewer_jti: str | None = None, reviewer_exp: int | None = None) -> None:
    """Consume a verified approval in the live ledger before attempting dispatch."""
    assert_active(scope)
    if not scope.qualified:
        raise GatewayError(403, "capability_denied")
    credentials = ((scope.jti, scope.exp),)
    if reviewer_jti is not None or reviewer_exp is not None:
        if (not isinstance(reviewer_jti, str) or CREDENTIAL_ID.fullmatch(reviewer_jti) is None
                or type(reviewer_exp) is not int or reviewer_exp <= _now()):
            raise GatewayError(401, "invalid_credential")
        credentials += ((reviewer_jti, reviewer_exp),)
    scope._revocations.reserve_approval(scope.realm, identifier, version, credentials=credentials)


def require_capability(scope: Scope, capability: str, *, domain: str | None = None,
                       task: str | None = None) -> None:
    assert_active(scope)
    if (capability not in scope.capabilities or domain is not None and domain != scope.domain
            or task is not None and task != scope.task):
        raise GatewayError(403, "capability_denied")


def issue_token(key: bytes, scope: Scope, ttl: int = 1800, *, revocations: Revocations | None = None) -> str:
    """Issue an HS256 bearer token for an authenticated local service caller."""
    if _has_qualification(scope):
        ledger = revocations or scope._revocations
        if ledger is None or scope.realm not in (None, ledger.realm):
            raise GatewayError(400, "invalid_scope")
        scope = replace(scope, jti=scope.jti or os.urandom(16).hex(), realm=ledger.realm, _revocations=ledger)
    if len(key) != 32 or type(ttl) is not int or ttl < 1 or not _valid_scope(scope):
        raise GatewayError(400, "invalid_scope")
    exp = _now() + ttl
    if scope.exp is not None:
        exp = min(exp, scope.exp)
    claims = {
        "aud": "kavach-gateway",
        "tenant": scope.tenant,
        "matter": scope.matter,
        "session": scope.session,
        "exp": exp,
        "policy": scope.policy,
        "adviser": scope.adviser,
        "synthetic": scope.synthetic,
    }
    if scope.application is not None:
        claims["application"] = scope.application
    if scope.qualified:
        scope._revocations.assert_active(scope.realm, scope.jti)
        claims.update(domain=scope.domain, task=scope.task, sub=scope.actor,
                      jti=scope.jti, realm=scope.realm, capabilities=sorted(scope.capabilities))
    header = _b64(b'{"alg":"HS256","typ":"JWT"}')
    body = header + "." + _b64(_json(claims))
    return body + "." + _b64(_mac(key, body.encode("ascii")))


def authenticate(key: bytes, authorization: str | None, revocations: Revocations | None = None) -> Scope:
    """Validate one actual credential before deriving any caller scope."""
    try:
        if len(key) != 32 or not authorization or len(authorization) > 2048:
            raise ValueError
        scheme, token = authorization.split(" ", 1)
        if scheme.lower() != "bearer":
            raise ValueError
        header, body, signature = token.split(".")
        expected = _mac(key, f"{header}.{body}".encode("ascii"))
        if not hmac.compare_digest(_unb64(signature), expected):
            raise ValueError
        settings = json.loads(_unb64(header).decode("utf-8"), object_pairs_hook=_unique_json)
        if settings not in ({"alg": "HS256"}, {"alg": "HS256", "typ": "JWT"}):
            raise ValueError
        claims = json.loads(_unb64(body).decode("utf-8"), object_pairs_hook=_unique_json)
        required = {"aud", "tenant", "matter", "session", "exp", "policy"}
        if (not isinstance(claims, dict) or not required <= claims.keys()
                or claims.keys() - required - {"adviser", "synthetic", "application"} - QUALIFIED_CLAIMS
                or ("application" in claims and not isinstance(claims["application"], str))
                or claims["aud"] != "kavach-gateway" or type(claims["exp"]) is not int):
            raise ValueError
        scope = Scope(claims["tenant"], claims["matter"], claims["session"], claims["policy"],
                      claims.get("adviser", False), claims.get("synthetic", False), claims["exp"],
                      application=claims.get("application"))
        if claims.keys() & QUALIFIED_CLAIMS:
            if not QUALIFIED_CLAIMS <= claims.keys():
                raise ValueError
            capabilities = claims["capabilities"]
            if (not isinstance(capabilities, list) or not capabilities or len(capabilities) > len(CAPABILITIES)
                    or any(not isinstance(capability, str) for capability in capabilities)
                    or len(set(capabilities)) != len(capabilities)):
                raise ValueError
            scope = replace(scope, domain=claims["domain"], task=claims["task"], actor=claims["sub"],
                            jti=claims["jti"], realm=claims["realm"], capabilities=frozenset(capabilities),
                            _revocations=revocations)
            if not scope.qualified:
                raise ValueError
        if not _valid_scope(scope):
            raise ValueError
        assert_active(scope)
        return scope
    except (ValueError, RecursionError):
        raise GatewayError(401, "invalid_credential") from None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS vault_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    fingerprint BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS vault_material (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    generation BLOB NOT NULL,
    realm TEXT,
    sealed BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
    scope BLOB NOT NULL,
    kind TEXT NOT NULL,
    identifier TEXT NOT NULL,
    lookup BLOB,
    expires INTEGER NOT NULL,
    ciphertext BLOB NOT NULL,
    PRIMARY KEY (scope, kind, identifier),
    UNIQUE (scope, kind, lookup)
);
CREATE INDEX IF NOT EXISTS entries_expires ON entries(expires);
"""


class Vault:
    """Short SQLite transactions enforce scope, atomic identity, and expiry."""

    def __init__(self, path: Path, key: bytes, ttl: int = 1800, *, revocations: Revocations | None = None,
                 bind_ledger: bool = True):
        if len(key) != 32 or type(ttl) is not int or ttl < 1:
            raise GatewayError(500, "invalid_vault_configuration")
        self.path = Path(path).absolute()
        self.ttl = ttl
        self._revocations = revocations
        realm = revocations.realm if revocations is not None else None
        if revocations is not None:
            revocations.assert_current()
        fingerprint = _mac(key, b"kavach/v1/key-verifier")
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
            if not self.path.is_file() or self.path.is_symlink():
                raise OSError
            if os.name == "posix" and self.path.stat().st_mode & 0o077:
                raise OSError
            with self._connection(write=True, verify_material=False) as connection:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        connection.execute(statement)
                connection.execute("INSERT OR IGNORE INTO vault_key VALUES (1, ?)", (fingerprint,))
                actual, = connection.execute("SELECT fingerprint FROM vault_key WHERE id = 1").fetchone()
                if not hmac.compare_digest(fingerprint, actual):
                    raise GatewayError(500, "invalid_vault_key")
                material = connection.execute("SELECT generation, realm, sealed FROM vault_material WHERE id = 1").fetchone()
                if material is None:
                    if not bind_ledger:
                        raise GatewayError(503, "revocations_unavailable")
                    # Old rows were keyed directly from the configured master key.
                    row_key = _mac(key, b"kavach/v1/encryption")
                    lookup_key = _mac(key, b"kavach/v1/lookup")
                    review_key = os.urandom(32)
                    generation = self._save_material(connection, key, fingerprint, realm, row_key, lookup_key, review_key)
                else:
                    generation, stored_realm, sealed = material
                    if stored_realm != realm and (stored_realm is not None or not bind_ledger):
                        raise GatewayError(503, "revocations_unavailable")
                    row_key, lookup_key, review_key = self._open_material(key, fingerprint, generation, stored_realm, sealed)
                    if stored_realm != realm:
                        generation = self._save_material(connection, key, fingerprint, realm, row_key, lookup_key, review_key)
        except OSError:
            raise GatewayError(503, "vault_unavailable") from None
        self._fingerprint = fingerprint
        self._generation = generation
        self._realm = realm
        self._cipher = AESGCM(row_key)
        self._lookup_key = lookup_key
        self._review_key = review_key

    @contextmanager
    def _connection(self, *, write: bool = False, verify_material: bool = True, timeout: float = 5):
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=timeout)) as connection, connection:
                connection.execute("PRAGMA secure_delete = ON")
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if verify_material:
                    state = connection.execute(
                        "SELECT generation, fingerprint FROM vault_material JOIN vault_key USING (id) WHERE id = 1"
                    ).fetchone()
                    if state != (self._generation, self._fingerprint):
                        raise GatewayError(503, "vault_key_changed")
                yield connection
        except sqlite3.Error:
            raise GatewayError(503, "vault_unavailable") from None

    def _scope_key(self, scope: Scope, *, release_id: str | None = None) -> bytes:
        assert_active(scope)
        parts = ["scope", scope.tenant, scope.matter, scope.session]
        if scope.qualified:
            if (self._revocations is None or self._revocations.realm != scope.realm
                    or self._revocations.path != scope._revocations.path):
                raise GatewayError(503, "revocations_unavailable")
            parts += [scope.realm, scope.domain, scope.task]
        if scope.application is not None:
            parts += ["application", scope.application]
        if release_id is not None:
            parts += ["codex-release", release_id]
        return _mac(self._lookup_key, _json(parts))

    @staticmethod
    def _aad(scope: bytes, kind: str, identifier: str, expires: int, lookup: bytes | None) -> bytes:
        return _json([scope.hex(), kind, identifier, expires, lookup.hex() if lookup is not None else None])

    @staticmethod
    def _material_aad(fingerprint: bytes, generation: bytes, realm: str | None) -> bytes:
        return _json(["vault material", fingerprint.hex(), generation.hex(), realm])

    @classmethod
    def _save_material(cls, connection, key: bytes, fingerprint: bytes, realm: str | None,
                       row_key: bytes, lookup_key: bytes, review_key: bytes) -> bytes:
        cipher = AESGCM(_mac(key, b"kavach/v2/wrapping"))
        generation, nonce = os.urandom(16), os.urandom(12)
        sealed = nonce + cipher.encrypt(nonce, row_key + lookup_key + review_key,
                                        cls._material_aad(fingerprint, generation, realm))
        connection.execute("INSERT OR REPLACE INTO vault_material VALUES (1, ?, ?, ?)", (generation, realm, sealed))
        return generation

    @classmethod
    def _open_material(cls, key: bytes, fingerprint: bytes, generation: bytes,
                       realm: str | None, sealed: bytes) -> tuple[bytes, bytes, bytes]:
        try:
            cipher = AESGCM(_mac(key, b"kavach/v2/wrapping"))
            material = cipher.decrypt(sealed[:12], sealed[12:], cls._material_aad(fingerprint, generation, realm))
            if len(material) != 96:
                raise ValueError
            return material[:32], material[32:64], material[64:]
        except (InvalidTag, AttributeError, TypeError, ValueError):
            raise GatewayError(503, "vault_unavailable") from None

    def _persist(self, connection, scope: bytes, kind: str, identifier: str,
                 value: bytes, expires: int, lookup: bytes | None = None) -> None:
        ciphertext = self._seal(scope, kind, identifier, value, expires, lookup)
        connection.execute("INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?)",
                           (scope, kind, identifier, lookup, expires, ciphertext))

    def _seal(self, scope: bytes, kind: str, identifier: str,
              value: bytes, expires: int, lookup: bytes | None, *, cipher: AESGCM | None = None) -> bytes:
        nonce = os.urandom(12)
        return nonce + (cipher or self._cipher).encrypt(nonce, value, self._aad(scope, kind, identifier, expires, lookup))

    def _open_entry(self, scope: bytes, kind: str, identifier: str, expires: int,
                    lookup: bytes | None, packed: bytes) -> bytes:
        try:
            return self._cipher.decrypt(packed[:12], packed[12:], self._aad(scope, kind, identifier, expires, lookup))
        except (InvalidTag, AttributeError, TypeError, ValueError):
            raise GatewayError(503, "vault_unavailable") from None

    def _retrieve(self, connection, scope: bytes, kind: str, identifier: str, now: int,
                  *, renew_until: int | None = None) -> bytes:
        row = connection.execute(
            "SELECT expires, lookup, ciphertext FROM entries "
            "WHERE scope = ? AND kind = ? AND identifier = ? AND expires > ?",
            (scope, kind, identifier, now),
        ).fetchone()
        if row is None:
            raise GatewayError(404 if kind == "file" else 422,
                               "file_not_found" if kind == "file" else "invalid_vault_token")
        return self._open_or_renew(connection, scope, kind, identifier, row, renew_until)

    def _open_or_renew(self, connection, scope, kind, identifier, row, renew_until):
        expires, lookup, packed = row
        value = self._open_entry(scope, kind, identifier, expires, lookup, packed)
        if renew_until is not None and renew_until > expires:
            ciphertext = self._seal(scope, kind, identifier, value, renew_until, lookup)
            connection.execute(
                "UPDATE entries SET expires = ?, ciphertext = ? WHERE scope = ? AND kind = ? AND identifier = ?",
                (renew_until, ciphertext, scope, kind, identifier),
            )
        return value

    def _renew_document_tokens(self, connection, owner: bytes, tokens: list[str], now: int) -> None:
        for token in tokens:
            self._retrieve(connection, owner, "text", token, now, renew_until=now + self.ttl)

    def _prune_expired(self, connection, now):
        if self._revocations is None:
            connection.execute("DELETE FROM entries WHERE expires <= ?", (now,))
            return
        connection.execute("DELETE FROM entries WHERE expires <= ? AND kind != 'file'", (now,))
        expired = connection.execute("SELECT scope, identifier FROM entries WHERE expires <= ? AND kind = 'file'",
                                     (now,)).fetchall()
        if expired:
            held = self._revocations.held_files()
            connection.executemany("DELETE FROM entries WHERE scope = ? AND kind = 'file' AND identifier = ?",
                                   (item for item in expired if item not in held))

    def verify(self) -> int:
        """Inspect structure and authenticate every stored entry without revealing it."""
        if self._revocations is not None:
            self._revocations.assert_current()
        with self._connection() as connection:
            if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise GatewayError(503, "vault_unavailable")
            count = 0
            for row in connection.execute("SELECT scope, kind, identifier, expires, lookup, ciphertext FROM entries"):
                self._open_entry(*row)
                count += 1
        return count

    def is_ready(self) -> bool:
        """Test a bounded write lock and the loaded key generation on the actual vault."""
        try:
            with self._connection(write=True, timeout=0.25) as db:
                db.execute("SELECT identifier FROM entries LIMIT 0")
            return True
        except GatewayError:
            return False

    def review_key(self) -> bytes:
        """Return independently wrapped key material for the local review queue."""
        with self._connection():
            return self._review_key

    def rotate_key(self, replacement: bytes) -> int:
        """Reencrypt live rows and change the active key in one SQLite transaction."""
        if len(replacement) != 32:
            raise GatewayError(500, "invalid_vault_key")
        if self._revocations is not None:
            self._revocations.assert_current()
        fingerprint = _mac(replacement, b"kavach/v1/key-verifier")
        if hmac.compare_digest(fingerprint, self._fingerprint):
            raise GatewayError(409, "vault_key_unchanged")
        row_key = _mac(replacement, b"kavach/v1/encryption")
        cipher = AESGCM(row_key)
        with self._connection(write=True) as connection:
            self._prune_expired(connection, _now())
            count = 0
            for row in connection.execute(
                "SELECT rowid, scope, kind, identifier, expires, lookup, ciphertext FROM entries ORDER BY rowid"
            ):
                rowid, scope, kind, identifier, expires, lookup, _ = row
                value = self._open_entry(*row[1:])
                sealed = self._seal(scope, kind, identifier, value, expires, lookup, cipher=cipher)
                connection.execute("UPDATE entries SET ciphertext = ? WHERE rowid = ?", (sealed, rowid))
                count += 1
            generation = self._save_material(connection, replacement, fingerprint, self._realm,
                                             row_key, self._lookup_key, self._review_key)
            connection.execute("UPDATE vault_key SET fingerprint = ? WHERE id = 1", (fingerprint,))
        self._fingerprint = fingerprint
        self._generation = generation
        self._cipher = cipher
        return count

    def mask(self, scope: Scope, text: str, *, required_values=(), action="tokenize") -> str:
        protected = () if scope.qualified else structural_packs.required_values(text).union(required_values)
        plan = analyze_text(text, protected=protected, structural=not scope.qualified)
        return self.apply_plan(scope, plan, action=action)

    def apply_plan(self, scope: Scope, plan: TextPlan, *, action="tokenize", release_id=None) -> str:
        owner = self._scope_key(scope, release_id=release_id)
        if not plan.ranges:
            return plan.text
        if action in ("redact", "aliases"):
            def substitute(original, is_name):
                if action == "aliases" and is_name:
                    seed = _mac(self._lookup_key, b"kavach/aliases/v1\0" + owner + original.encode())
                    alias = person_name_surrogate(original, Random(seed))
                    if original.casefold() not in alias.casefold():
                        return alias
                return "[REDACTED]"

            return plan.render(substitute)

        with self._connection(write=True) as connection:
            now = _now()
            self._prune_expired(connection, now)
            tokens: dict[str, str] = {}

            def tokenize(value, _is_name):
                if value in tokens:
                    return tokens[value]
                encoded = value.encode("utf-8")
                lookup = _mac(self._lookup_key, owner + encoded)
                row = connection.execute(
                    "SELECT identifier FROM entries WHERE scope = ? AND kind = 'text' AND lookup = ?",
                    (owner, lookup),
                ).fetchone()
                if row is None:
                    token = TOKEN_PREFIX + os.urandom(16).hex() + ">"
                    self._persist(connection, owner, "text", token, encoded, now + self.ttl, lookup)
                else:
                    token, = row
                    self._retrieve(connection, owner, "text", token, now, renew_until=now + self.ttl)
                tokens[value] = token
                return token

            return plan.render(tokenize)

    def assistant_terms(self, scope, namespace, additions=()):
        """Encrypted literal corrections. Reads never renew the lifetime of a term."""
        owner = self._scope_key(scope, release_id=namespace)
        with self._connection(write=bool(additions)) as db:
            now = _now()
            if additions:
                self._prune_expired(db, now)
            rows = db.execute(
                "SELECT identifier, expires, lookup, ciphertext FROM entries "
                "WHERE scope=? AND kind='term' AND expires>? LIMIT 129", (owner, now),
            )
            terms = {self._open_entry(owner, "term", *row).decode("utf-8") for row in rows}
            added = set(additions) - terms
            if len(terms) + len(added) > 128:
                raise GatewayError(422, "assist_memory_capacity")
            for term in added:
                value = term.encode("utf-8")
                identifier = _mac(self._lookup_key, owner + value).hex()
                self._persist(db, owner, "term", identifier, value, now + self.ttl)
            return tuple(sorted(terms | added))

    def token_categories(self, scope, release_id, tokens, categorize):
        """Use scoped token values only inside the gateway to classify substitutions."""
        owner = self._scope_key(scope, release_id=release_id)
        with self._connection() as db:
            now = _now()
            return {token: categorize(self._retrieve(db, owner, "text", token, now).decode("utf-8"))
                    for token in tokens}

    def assistant_history(self, scope, release_id, prefix, displayed, *, masked=None):
        """Bind a checked cloud reply to the preceding conversation, storing only masked text."""
        owner = self._scope_key(scope, release_id=release_id)
        identifier = _mac(self._lookup_key, owner + _json([prefix, displayed])).hex()
        now = _now()
        if masked is None:
            with self._connection() as db:
                content = self._retrieve(db, owner, "assistant", identifier, now).decode("utf-8")
            self.validate_tokens(scope, content, release_id=release_id)
            return content
        with self._connection(write=True) as db:
            self._prune_expired(db, now)
            db.execute("DELETE FROM entries WHERE scope=? AND kind='assistant' AND identifier=?",
                       (owner, identifier))
            self._persist(db, owner, "assistant", identifier, masked.encode("utf-8"), now + self.ttl)

    def validate_tokens(self, scope: Scope, text: str, *, release_id: str) -> None:
        """Verify agent history without granting the caller reveal permission."""
        owner = self._scope_key(scope, release_id=release_id)
        with self._connection() as connection:
            now = _now()
            for token in _protected_tokens(text):
                self._retrieve(connection, owner, "text", token, now)

    def restore(self, scope: Scope, text: str, *, release_id=None) -> str:
        if scope.qualified:
            require_capability(scope, "reveal")
        owner = self._scope_key(scope, release_id=release_id)
        if TOKEN_PREFIX not in text:
            return text
        tokens = _protected_tokens(text)
        now = _now()
        with self._connection() as connection:
            if len(tokens) <= 1:
                values = {token: self._retrieve(connection, owner, "text", token, now).decode("utf-8")
                          for token in tokens}
            else:
                values = {}
                for offset in range(0, len(tokens), 128):
                    group = tokens[offset:offset + 128]
                    placeholders = ",".join("?" for _ in group)
                    rows = connection.execute(
                        "SELECT identifier, expires, lookup, ciphertext FROM entries "
                        f"WHERE scope = ? AND kind = 'text' AND expires > ? AND identifier IN ({placeholders})",
                        (owner, now, *group),
                    )
                    found = {token: (expires, lookup, packed) for token, expires, lookup, packed in rows}
                    for token in group:
                        if token not in found:
                            raise GatewayError(422, "invalid_vault_token")
                        values[token] = self._open_entry(owner, "text", token, *found[token]).decode("utf-8")
        return TOKEN.sub(lambda match: values[match.group()], text)

    def file_owner(self, scope: Scope) -> bytes:
        return self._scope_key(scope)

    def put_file(self, scope: Scope, record: dict, *, protected_text: str | None = None,
                 identifier: str | None = None) -> str:
        owner = self._scope_key(scope)
        identifier = identifier or "file_" + os.urandom(16).hex()
        tokens = _protected_tokens(protected_text) if protected_text is not None else []
        content = FILE_RECORD_PREFIX + _json({"record": record, "tokens": tokens})
        with self._connection(write=True) as connection:
            now = _now()
            self._prune_expired(connection, now)
            self._renew_document_tokens(connection, owner, tokens, now)
            self._persist(connection, owner, "file", identifier, content, now + self.ttl)
            if scope.qualified and not tokens and isinstance(record.get("projection"), str):
                reference = _json({key: record[key] for key in ("upstream_id", "qualification", "projection")})
                self._persist(connection, owner, "file_reference", identifier, reference, now + self.ttl)
        return identifier

    def get_file(self, scope: Scope, identifier: str, *, renew_tokens: bool = False) -> dict:
        if scope.qualified:
            require_capability(scope, "reveal")
        return self._read_file(scope, identifier, renew_tokens=renew_tokens)

    def get_file_reference(self, scope: Scope, identifier: str, *, renew_tokens: bool = False,
                           qualification: dict | None = None) -> str:
        return self.get_file_evidence(scope, identifier, renew_tokens=renew_tokens, qualification=qualification)[0]

    def get_file_evidence(self, scope: Scope, identifier: str, *, renew_tokens: bool = False,
                          qualification: dict | None = None) -> tuple[str, str | None]:
        record = self._file_reference(scope, identifier, qualification) if scope.qualified else None
        if record is None:
            record = self._read_file(scope, identifier, renew_tokens=renew_tokens,
                                     reference=True, qualification=qualification)
        upstream_id = record.get("upstream_id")
        if not isinstance(upstream_id, str) or FILE_REFERENCE.fullmatch(upstream_id) is None:
            raise GatewayError(500, "invalid_stored_file")
        return upstream_id, record.get("projection")

    def _file_reference(self, scope, identifier, qualification):
        owner = self._scope_key(scope)
        if self._revocations.blocked_file(owner, identifier):
            raise GatewayError(404, "file_not_found")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT expires, lookup, ciphertext FROM entries "
                "WHERE scope = ? AND kind = 'file_reference' AND identifier = ?",
                (owner, identifier),
            ).fetchone()
            if row is None:
                return None
            if row[0] <= _now():
                raise GatewayError(404, "file_not_found")
            record = json.loads(self._open_entry(owner, "file_reference", identifier, *row))
        if qualification is None or qualification != record.get("qualification"):
            raise GatewayError(404, "file_not_found")
        return record

    def _read_file(self, scope: Scope, identifier: str, *, renew_tokens: bool,
                   reference: bool = False, qualification: dict | None = None) -> dict:
        owner = self._scope_key(scope)
        if scope.qualified and self._revocations.blocked_file(owner, identifier):
            raise GatewayError(404, "file_not_found")
        with self._connection(write=renew_tokens) as connection:
            now = _now()
            content = self._retrieve(connection, owner, "file", identifier, now)
            if not content.startswith(FILE_RECORD_PREFIX):
                if renew_tokens or reference and scope.qualified:
                    raise GatewayError(422, "file_refresh_unavailable")
                return json.loads(content)
            value = json.loads(content[len(FILE_RECORD_PREFIX):])
            record = value["record"]
            if reference and scope.qualified and (qualification is None or qualification != record.get("qualification")):
                raise GatewayError(404, "file_not_found")
            if renew_tokens:
                self._renew_document_tokens(connection, owner, value["tokens"], now)
            return record

    def legacy_deletion_target(self, scope: Scope, identifier: str) -> tuple[str, str]:
        require_capability(scope, "delete")
        record = self._read_file(scope, identifier, renew_tokens=False)
        binding = record.get("qualification")
        if not isinstance(binding, dict) or not isinstance(binding.get("destination"), str):
            raise GatewayError(409, "file_lifecycle_unavailable")
        return binding["destination"], record.get("upstream_id")

    def purge_file(self, owner: bytes, identifier: str) -> None:
        with self._connection(write=True) as connection:
            connection.execute("DELETE FROM entries WHERE scope = ? AND kind IN ('file', 'file_reference') AND identifier = ?",
                               (owner, identifier))


def _loopback_origin(url: str | None) -> str | None:
    if url is None:
        return None
    try:
        if not url or any(character.isspace() for character in url):
            raise ValueError
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.path not in ("", "/") or "?" in url or "#" in url):
            raise ValueError
        address = ipaddress.ip_address(parts.hostname)
        if not address.is_loopback or getattr(address, "scope_id", None) is not None:
            raise ValueError
        if parts.port == 0:
            raise ValueError
        host = f"[{address}]" if isinstance(address, ipaddress.IPv6Address) else str(address)
        default_port = 443 if parts.scheme == "https" else 80
        port = f":{parts.port}" if parts.port not in (None, default_port) else ""
        return f"{parts.scheme}://{host}{port}"
    except ValueError:
        raise GatewayError(500, "invalid_provider_origin") from None


class _RejectProviderCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


class Sender:
    """One outbound attempt at a configured loopback endpoint after policy checks."""

    def __init__(self, local_url: str, external_url: str | None = None,
                 ollama_url: str | None = None, decider_url: str | None = None, *, read_timeout: float = 15.0):
        if not 1 <= read_timeout <= 300:
            raise GatewayError(500, "invalid_provider_timeout")
        if local_url is None:
            raise GatewayError(500, "invalid_provider_origin")
        self._origins = {
            "local": _loopback_origin(local_url),
            "local-structured": _loopback_origin(ollama_url),
            "local-decider": _loopback_origin(decider_url),
            "privacy-decider": _loopback_origin(decider_url),
            "synthetic-external": _loopback_origin(external_url),
        }
        external = self._origins["synthetic-external"]
        if external is not None and any(origin == external for backend, origin in self._origins.items()
                                        if backend != "synthetic-external"):
            raise GatewayError(500, "invalid_provider_origin")
        self._client = httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                         timeout=httpx.Timeout(15.0, read=read_timeout),
                                         cookies=CookieJar(policy=_RejectProviderCookies()))

    def destination(self, backend: str) -> str:
        origin = self._origins.get(backend)
        if origin is None:
            raise GatewayError(503, "provider_unavailable")
        return origin

    async def request(self, scope: Scope, method: str, path: str, *, json=None,
                      files=None, data=None, stream: bool = False, backend: str = "local",
                      content: bytes | None = None, content_type: str | None = None,
                      check_policy=None) -> httpx.Response:
        assert_active(scope)
        file_delete = method == "DELETE" and backend == "local" and re.fullmatch(
            r"/v1/files/file-[A-Za-z0-9_-]{1,120}", path,
        ) and all(item is None for item in (json, files, data, content, content_type)) and not stream
        if file_delete:
            require_capability(scope, "delete")
        if backend == "local":
            if ((method, path) not in LOCAL_ROUTES and not file_delete
                    and not (method == "GET" and FILE_PATH.fullmatch(path))):
                audit_event("dispatch", "denied", route=path)
                raise GatewayError(403, "destination_denied")
        elif backend == "privacy-decider":
            require_capability(scope, "submit", domain="privacy", task="assist")
            if (method != "POST" or path != "/v1/decisions" or not isinstance(json, dict)
                    or any(item is not None for item in (files, data, content, content_type)) or stream):
                raise GatewayError(403, "destination_denied")
        elif (not scope.adviser or method != "POST" or path != ADVISER_ROUTES.get(backend)
              or files is not None or data is not None or stream):
            audit_event("dispatch", "denied", route=path)
            raise GatewayError(403, "destination_denied")
        if content is None and content_type is not None:
            audit_event("dispatch", "denied", route=path)
            raise GatewayError(400, "invalid_dispatch_content")
        if content is not None:
            if (not isinstance(content, bytes) or any(value is not None for value in (json, files, data))
                    or not isinstance(content_type, str) or method != "POST"
                    or (content_type != "application/json" if path != "/v1/files"
                        else MULTIPART_TYPE.fullmatch(content_type) is None)):
                audit_event("dispatch", "denied", route=path)
                raise GatewayError(400, "invalid_dispatch_content")
        if backend == "synthetic-external":
            if scope.policy != "CLOUD_ALLOWED" or not scope.synthetic:
                audit_event("dispatch", "denied", route=path)
                raise GatewayError(403, "destination_denied")
            from .adviser import validate_decisions_payload

            if not validate_decisions_payload(json if content is None else _decision_body(content)):
                audit_event("dispatch", "denied", route=path)
                raise GatewayError(403, "destination_denied")
        origin = self.destination(backend)

        try:
            headers = {"Content-Type": content_type} if content is not None else None
            request = self._client.build_request(method, origin + path, headers=headers, content=content,
                                                 json=json, files=files, data=data)
            if scope.qualified:
                assert_active(scope)
            if check_policy is not None:
                check_policy()
            audit_event("dispatch", "attempt", route=path)
            response = await self._client.send(request, stream=stream)
        except httpx.HTTPError:
            audit_event("dispatch", "failed", route=path)
            raise GatewayError(503, "provider_unavailable") from None
        if not response.is_success and not (file_delete and response.status_code == 404):
            audit_event("dispatch", "failed", route=path)
            await response.aclose()
            raise GatewayError(502, "provider_error")
        audit_event("dispatch", "success", route=path)
        return response

    async def aclose(self) -> None:
        await self._client.aclose()


def _decision_body(content: bytes):
    try:
        return json.loads(content.decode("utf-8"), object_pairs_hook=_unique_json)
    except (ValueError, RecursionError):
        raise GatewayError(403, "destination_denied") from None
