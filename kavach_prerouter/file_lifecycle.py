"""Scope-owned provider deletion receipts kept outside content backups."""

import hmac
import json
import os
import re
import stat
import time
from contextlib import contextmanager

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import GatewayError
from .security import require_capability


_FILE = re.compile(r"file_[0-9a-f]{32}")
_PROVIDER_FILE = re.compile(r"file-[A-Za-z0-9_-]{1,120}")
_FIELDS = "target, review, held, state, local_purged, review_purged, retain_until"


class FileLifecycle:
    def __init__(self, vault, ledger, review):
        self.vault = vault
        self.ledger = ledger
        self.review = review
        self.cipher = AESGCM(hmac.digest(vault.review_key(), b"kavach/file-lifecycle/v1", "sha256"))

    def _access(self, scope, identifier, capability):
        require_capability(scope, capability)
        if not _FILE.fullmatch(identifier):
            raise GatewayError(404, "file_not_found")
        return self.vault.file_owner(scope), identifier

    @contextmanager
    def deletion_slot(self, scope, identifier):
        from fcntl import LOCK_EX, LOCK_NB, flock

        if "delete" not in scope.capabilities:
            raise GatewayError(403, "capability_denied")
        if not _FILE.fullmatch(identifier):
            raise GatewayError(404, "file_not_found")
        bucket = int(identifier[-2:], 16) % 64
        lock = self.ledger.path.with_name(self.ledger.path.name + f".delete-{bucket:02d}.lock")
        try:
            fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError:
            raise GatewayError(503, "file_lifecycle_unavailable") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
                raise GatewayError(503, "file_lifecycle_unavailable")
            try:
                flock(fd, LOCK_EX | LOCK_NB)
            except BlockingIOError:
                raise GatewayError(409, "file_deletion_in_progress") from None
            except OSError:
                raise GatewayError(503, "file_lifecycle_unavailable") from None
            yield
        finally:
            os.close(fd)

    def _seal(self, owner, identifier, origin, upstream):
        if not isinstance(upstream, str) or not _PROVIDER_FILE.fullmatch(upstream):
            raise GatewayError(409, "file_lifecycle_unavailable")
        nonce = os.urandom(12)
        body = json.dumps([origin, upstream], separators=(",", ":")).encode()
        return nonce + self.cipher.encrypt(nonce, body, owner + identifier.encode())

    def reserve_upload(self, scope, review_id):
        identifier = "file_" + os.urandom(16).hex()
        owner, identifier = self._access(scope, identifier, "submit")
        with self.ledger.file_authority(write=True) as db:
            db.execute("INSERT INTO file_lifecycle (owner, identifier, review, state, retain_until) "
                       "VALUES (?, ?, ?, 'upload_unconfirmed', ?)",
                       (owner, identifier, review_id, int(time.time()) + self.vault.ttl))
        return identifier

    def register(self, scope, identifier, origin, upstream):
        owner, identifier = self._access(scope, identifier, "submit")
        target = self._seal(owner, identifier, origin, upstream)
        with self.ledger.file_authority(write=True) as db:
            updated = db.execute("UPDATE file_lifecycle SET target = ?, state = 'active', retain_until = ? "
                                 "WHERE owner = ? AND identifier = ? AND state = 'upload_unconfirmed'",
                                 (target, int(time.time()) + self.vault.ttl, owner, identifier))
            if updated.rowcount != 1:
                raise GatewayError(503, "file_lifecycle_unavailable")

    @staticmethod
    def _read(db, owner, identifier):
        return db.execute(f"SELECT {_FIELDS} FROM file_lifecycle WHERE owner = ? AND identifier = ?",
                          (owner, identifier)).fetchone()

    @staticmethod
    def _receipt(identifier, row):
        _, review, held, state, original, review_purged, retain_until = row
        return {
            "id": identifier,
            "object": "file",
            "deleted": state == "deleted",
            "state": state,
            "hold": bool(held),
            "original": "purged" if original else "unchecked",
            "provider": {"active": "present", "deleting": "pending", "deleted": "absent",
                         "upload_unconfirmed": "unconfirmed"}[state],
            "review_snapshot": ("purged" if review_purged else "pending") if review else "unlinked",
            "backup_media": "unverified",
            "retain_until": retain_until,
        }

    def status(self, scope, identifier):
        owner, identifier = self._access(scope, identifier, "delete")
        with self.ledger.file_authority() as db:
            row = self._read(db, owner, identifier)
        if row is None:
            raise GatewayError(404, "file_not_found")
        return self._receipt(identifier, row)

    def check_delete_owner(self, scope, identifier):
        owner, identifier = self._access(scope, identifier, "delete")
        with self.ledger.file_authority() as db:
            exists = self._read(db, owner, identifier) is not None
        if not exists:
            self.vault.legacy_deletion_target(scope, identifier)

    def receipts(self, scope):
        require_capability(scope, "delete")
        owner = self.vault.file_owner(scope)
        with self.ledger.file_authority() as db:
            rows = db.execute(f"SELECT identifier, {_FIELDS} FROM file_lifecycle WHERE owner = ? "
                              "ORDER BY state = 'deleting' DESC, identifier LIMIT 100", (owner,))
            return {"receipts": [self._receipt(row[0], row[1:]) for row in rows]}

    def due(self, scope):
        require_capability(scope, "delete")
        owner = self.vault.file_owner(scope)
        with self.ledger.file_authority() as db:
            rows = db.execute("SELECT identifier FROM file_lifecycle WHERE owner = ? AND held = 0 "
                              "AND state IN ('active', 'deleting') AND (state = 'deleting' OR retain_until <= ?) "
                              "ORDER BY retain_until, identifier LIMIT 10", (owner, int(time.time())))
            return [row[0] for row in rows]

    def set_hold(self, scope, identifier, hold):
        owner, identifier = self._access(scope, identifier, "operate")
        with self.ledger.file_authority(write=True) as db:
            row = self._read(db, owner, identifier)
            if row is None:
                raise GatewayError(404, "file_not_found")
            if row[3] != "active":
                raise GatewayError(409, "file_already_deleting")
            if hold and not row[2] and row[-1] is not None and row[-1] <= int(time.time()):
                raise GatewayError(409, "file_retention_expired")
            db.execute("UPDATE file_lifecycle SET held = ? WHERE owner = ? AND identifier = ?",
                       (int(hold), owner, identifier))
            return self._receipt(identifier, self._read(db, owner, identifier))

    def begin(self, scope, identifier):
        owner, identifier = self._access(scope, identifier, "delete")
        with self.ledger.file_authority() as db:
            existing = self._read(db, owner, identifier)
        legacy = None
        if existing is None:
            origin, upstream = self.vault.legacy_deletion_target(scope, identifier)
            legacy = self._seal(owner, identifier, origin, upstream)
        with self.ledger.file_authority(write=True) as db:
            if legacy is not None:
                db.execute("INSERT OR IGNORE INTO file_lifecycle (owner, identifier, target) VALUES (?, ?, ?)",
                           (owner, identifier, legacy))
            row = self._read(db, owner, identifier)
            if row[3] == "upload_unconfirmed":
                raise GatewayError(409, "provider_reconciliation_required")
            if row[2]:
                raise GatewayError(409, "file_held")
            if row[3] == "active":
                db.execute("UPDATE file_lifecycle SET state = 'deleting' WHERE owner = ? AND identifier = ?",
                           (owner, identifier))
            target, review, _, state, *_ = self._read(db, owner, identifier)
        self.vault.purge_file(owner, identifier)
        if review is not None:
            self.review.erase_upload(scope, review)
        with self.ledger.file_authority(write=True) as db:
            db.execute("UPDATE file_lifecycle SET local_purged = 1, review_purged = ? "
                       "WHERE owner = ? AND identifier = ?", (int(review is not None), owner, identifier))
            receipt = self._receipt(identifier, self._read(db, owner, identifier))
        if state == "deleted":
            return receipt, None
        try:
            origin, upstream = json.loads(self.cipher.decrypt(target[:12], target[12:], owner + identifier.encode()))
        except (InvalidTag, ValueError, TypeError):
            raise GatewayError(503, "file_lifecycle_unavailable") from None
        return receipt, (origin, upstream)

    def acknowledge(self, scope, identifier):
        owner, identifier = self._access(scope, identifier, "delete")
        with self.ledger.file_authority(write=True) as db:
            db.execute("UPDATE file_lifecycle SET state = 'deleted', target = NULL "
                       "WHERE owner = ? AND identifier = ? AND state = 'deleting'", (owner, identifier))
            return self._receipt(identifier, self._read(db, owner, identifier))


async def delete_derivative(scope, sender, destination, upstream):
    if destination != sender.destination("local"):
        return False
    try:
        response = await sender.request(scope, "DELETE", "/v1/files/" + upstream)
    except GatewayError as error:
        if error.status in (502, 503):
            return False
        raise
    try:
        if response.status_code == 204:
            return True
        body = response.json()
        if response.status_code == 404:
            error = body.get("error") if isinstance(body, dict) else None
            return isinstance(error, dict) and error.get("code") == "file_not_found"
        return isinstance(body, dict) and body.get("id") == upstream and body.get("deleted") is True
    except ValueError:
        return False
    finally:
        await response.aclose()
