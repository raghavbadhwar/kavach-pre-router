"""Encrypted, scoped review records and atomic one-use dispatch authorizations."""

import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import GatewayError
from .observability import audit_event
from .security import (
    advance_review_version, assert_review_version, require_capability, reserve_review_dispatch,
)


_REVIEW_ID = re.compile(r"review_[0-9a-f]{32}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_key (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    fingerprint BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    identifier TEXT PRIMARY KEY,
    owner BLOB NOT NULL,
    expires INTEGER NOT NULL,
    encrypted BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS reviews_expiry ON reviews (expires);
"""


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class Wire:
    content_type: str
    content: bytes
    protected_text: str | None = None

    @cached_property
    def sha256(self):
        return hashlib.sha256(self.content).hexdigest()

    def pack(self):
        return {"content_type": self.content_type,
                "bytes_b64": base64.b64encode(self.content).decode("ascii"),
                "protected_text": self.protected_text}

    @classmethod
    def unpack(cls, value):
        return cls(value["content_type"], base64.b64decode(value["bytes_b64"], validate=True),
                   value.get("protected_text"))


class ReviewQueue:
    """Encrypt source, staged bytes, version and approvals under a dedicated key."""

    def __init__(self, path: Path, key: bytes, ttl: int = 900, *, initialize: bool = True, ledger=None):
        if len(key) != 32 or not 1 <= ttl <= 86400:
            raise GatewayError(500, "invalid_review_configuration")
        self.path = Path(path).absolute()
        self.ttl = ttl
        self.ledger = ledger
        self.cipher = AESGCM(hmac.digest(key, b"kavach/review/v1/encryption", "sha256"))
        self.owner_key = hmac.digest(key, b"kavach/review/v1/owner", "sha256")
        fingerprint = hmac.digest(key, b"kavach/review/v1/key-verifier", "sha256")
        try:
            if initialize:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                try:
                    fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    pass
                else:
                    os.close(fd)
            if not self.path.is_file() or self.path.is_symlink() or (
                os.name == "posix" and self.path.stat().st_mode & 0o077
            ):
                raise OSError
            with self.connect() as db:
                if initialize:
                    db.executescript(_SCHEMA)
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("INSERT OR IGNORE INTO review_key VALUES (1, ?)", (fingerprint,))
                row = db.execute("SELECT fingerprint FROM review_key WHERE singleton=1").fetchone()
                if row is None or not hmac.compare_digest(fingerprint, row[0]):
                    raise GatewayError(500, "invalid_review_key")
        except OSError:
            raise GatewayError(503, "review_unavailable") from None

    @contextmanager
    def connect(self):
        try:
            uri = self.path.as_uri() + "?mode=rw"
            with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
                db.execute("PRAGMA secure_delete=ON")
                yield db
        except sqlite3.Error:
            raise GatewayError(503, "review_unavailable") from None

    def _owner(self, scope):
        parts = [
            scope.realm, scope.tenant, scope.matter, scope.session, scope.domain, scope.task,
            scope.policy,
        ]
        if scope.application is not None:
            parts += ["application", scope.application]
        return hmac.digest(self.owner_key, json_bytes(parts), "sha256")

    def _protect(self, identifier, owner, expires, record):
        nonce = os.urandom(12)
        aad = json_bytes([identifier, owner.hex(), expires])
        return nonce + self.cipher.encrypt(nonce, json_bytes(record), aad)

    def _record(self, db, identifier, owner):
        if not _REVIEW_ID.fullmatch(identifier):
            raise GatewayError(404, "review_not_found")
        if self.ledger is not None and self.ledger.erased_review(identifier):
            raise GatewayError(404, "review_not_found")
        row = db.execute(
            "SELECT expires, encrypted FROM reviews WHERE identifier=? AND owner=? AND expires>?",
            (identifier, owner, int(time.time())),
        ).fetchone()
        if row is None:
            raise GatewayError(404, "review_not_found")
        expires, encrypted = row
        return expires, self._decode(identifier, owner, expires, encrypted)

    def erase_upload(self, scope, identifier):
        require_capability(scope, "delete")
        with self.connect() as db:
            db.execute("DELETE FROM reviews WHERE identifier = ?", (identifier,))

    def _decode(self, identifier, owner, expires, encrypted):
        try:
            plaintext = self.cipher.decrypt(
                encrypted[:12], encrypted[12:], json_bytes([identifier, owner.hex(), expires])
            )
            return json.loads(plaintext)
        except (InvalidTag, ValueError):
            raise GatewayError(503, "review_unavailable") from None

    def verify(self):
        """Validate the database and each encrypted row without exposing source."""
        with self.connect() as db:
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise GatewayError(503, "review_unavailable")
            count = 0
            for identifier, owner, expires, encrypted in db.execute(
                "SELECT identifier, owner, expires, encrypted FROM reviews"
            ):
                self._decode(identifier, owner, expires, encrypted)
                count += 1
            return count

    def _save(self, db, identifier, owner, expires, record):
        db.execute("UPDATE reviews SET encrypted=? WHERE identifier=?",
                   (self._protect(identifier, owner, expires, record), identifier))

    @staticmethod
    def _view(identifier, record, expires=None, *, reveal=False):
        packed = record.get("wire")
        wire = Wire.unpack(packed) if packed else None
        view = {
            "object": "kavach.review", "review_id": identifier, "state": record["state"],
            "version": record["version"], "sha256": wire.sha256 if wire else None,
        }
        if expires is not None:
            view.update({
                "expires": expires, "destination": record["destination"],
                "path": record["operation"]["path"],
                "content_type": wire.content_type if wire else None,
                "bytes_b64": packed["bytes_b64"] if packed else None,
            })
            if "projection" in record["operation"] or "masked_prompt" in record["operation"]:
                view["model"] = record["operation"]["model"]
            if reveal:
                view["source"] = {
                    key: value for key, value in record["source"].items() if key in ("text", "filename")
                }
        return view

    def hold(self, scope, *, operation, source, destination, policy_version):
        require_capability(scope, "submit")
        now = int(time.time())
        expires = min(now + self.ttl, scope.exp)
        identifier = "review_" + os.urandom(16).hex()
        owner = self._owner(scope)
        record = {
            "version": 1, "state": "held", "operation": operation, "source": source,
            "destination": destination, "policy_version": policy_version,
            "submitter": scope.actor, "wire": None, "approval": None,
        }
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.ledger is None:
                db.execute("DELETE FROM reviews WHERE expires<=?", (now,))
            else:
                expired = db.execute("SELECT identifier FROM reviews WHERE expires<=?", (now,)).fetchall()
                if expired:
                    held = self.ledger.held_reviews()
                    db.executemany("DELETE FROM reviews WHERE identifier=?",
                                   ((identifier,) for identifier, in expired if identifier not in held))
            db.execute("INSERT INTO reviews VALUES (?, ?, ?, ?)",
                       (identifier, owner, expires, self._protect(identifier, owner, expires, record)))
        audit_event("review", "held", route=operation["path"])
        return self._view(identifier, record)

    def inspect(self, scope, identifier):
        require_capability(scope, "review")
        owner = self._owner(scope)
        with self.connect() as db:
            expires, record = self._record(db, identifier, owner)
        return self._view(identifier, record, expires, reveal="reveal" in scope.capabilities)

    @staticmethod
    def _validate(record, version, policy_version):
        if type(version) is not int or version != record["version"]:
            raise GatewayError(409, "review_version_mismatch")
        if record["policy_version"] != policy_version:
            raise GatewayError(409, "review_policy_stale")

    @staticmethod
    def _validate_review_actor(scope, record):
        if scope.actor == record["submitter"]:
            raise GatewayError(403, "reviewer_must_differ")

    def correct(self, scope, identifier, version, policy_version, learn):
        """Retire a proposal when a reviewer identifies an unprotected source term."""
        require_capability(scope, "review", domain="privacy", task="assist")
        require_capability(scope, "reveal")
        owner = self._owner(scope)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expires, record = self._record(db, identifier, owner)
            self._validate(record, version, policy_version)
            self._validate_review_actor(scope, record)
            if record["state"] not in ("held", "staged"):
                raise GatewayError(409, "review_not_editable")
            learn(record["submitter"], record["operation"], record["source"])
            next_version = advance_review_version(scope, identifier, version)
            record.update(version=next_version, state="corrected", wire=None, approval=None)
            self._save(db, identifier, owner, expires, record)
        audit_event("review", "corrected", route=record["operation"]["path"])
        return self._view(identifier, record)

    def stage(self, scope, identifier, version, policy_version, build):
        require_capability(scope, "review")
        owner = self._owner(scope)
        with self.connect() as db:
            expires, record = self._record(db, identifier, owner)
        self._validate(record, version, policy_version)
        self._validate_review_actor(scope, record)
        if record["state"] not in ("held", "staged", "approved"):
            raise GatewayError(409, "review_not_editable")
        # Projection may consult the protected vault. Do not hold a write lock
        # on the queue while evaluating it.
        wire = build(record["operation"])
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expires, record = self._record(db, identifier, owner)
            self._validate(record, version, policy_version)
            if record["state"] not in ("held", "staged", "approved"):
                raise GatewayError(409, "review_not_editable")
            next_version = advance_review_version(scope, identifier, version)
            record.update(version=next_version, state="staged", wire=wire.pack(), approval=None)
            self._save(db, identifier, owner, expires, record)
        audit_event("review", "staged", route=record["operation"]["path"])
        return self._view(identifier, record, expires, reveal="reveal" in scope.capabilities)

    @staticmethod
    def _wire(record, sha256):
        if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
            raise GatewayError(400, "invalid_review_digest")
        if not record["wire"]:
            raise GatewayError(409, "review_not_staged")
        wire = Wire.unpack(record["wire"])
        if not hmac.compare_digest(sha256, wire.sha256):
            raise GatewayError(409, "review_digest_mismatch")
        return wire

    def approve(self, scope, identifier, version, sha256, policy_version):
        require_capability(scope, "review")
        owner = self._owner(scope)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expires, record = self._record(db, identifier, owner)
            self._validate(record, version, policy_version)
            self._validate_review_actor(scope, record)
            if record["state"] != "staged":
                raise GatewayError(409, "review_not_staged")
            self._wire(record, sha256)
            assert_review_version(scope, identifier, version)
            record.update(state="approved", approval={
                "actor": scope.actor, "jti": scope.jti, "exp": scope.exp,
                "version": version, "sha256": sha256,
            })
            self._save(db, identifier, owner, expires, record)
        audit_event("review", "approved", route=record["operation"]["path"])
        return self._view(identifier, record)

    def consume(self, scope, identifier, version, sha256, policy_version, destination, allowed_models,
                validate_operation=None):
        require_capability(scope, "submit")
        owner = self._owner(scope)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expires, record = self._record(db, identifier, owner)
            self._validate(record, version, policy_version)
            if record["submitter"] != scope.actor:
                raise GatewayError(403, "review_submitter_mismatch")
            approved = record["approval"]
            if record["state"] != "approved" or not approved:
                raise GatewayError(409, "review_not_approved")
            wire = self._wire(record, sha256)
            if approved["version"] != version or approved["sha256"] != wire.sha256:
                raise GatewayError(409, "review_approval_mismatch")
            if record["destination"] != destination:
                raise GatewayError(409, "review_destination_mismatch")
            operation = record["operation"]
            if operation["path"] != "/v1/files" and operation.get("model") not in allowed_models:
                raise GatewayError(409, "review_model_retired")
            if validate_operation is not None:
                validate_operation(operation)
            reserve_review_dispatch(
                scope, identifier, version, reviewer_jti=approved["jti"], reviewer_exp=approved["exp"],
            )
            record["state"] = "consumed"
            self._save(db, identifier, owner, expires, record)
        # Consumption is committed before I/O. A failed or interrupted send
        # cannot be retried with the same approval.
        audit_event("review", "dispatch", route=record["operation"]["path"])
        return record["operation"], record["source"], wire
