"""Independent revocation state for qualification credentials."""

import os
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3
import stat
import threading
import time

from .errors import GatewayError


REALM = re.compile(r"[0-9a-f]{32}")
CREDENTIAL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")
MAX_REVIEW_VERSION = 2**63 - 2
MAX_IDLE_READS = 4
FILE_LIFECYCLE_SCHEMA = """CREATE TABLE IF NOT EXISTS file_lifecycle (
    owner BLOB NOT NULL, identifier TEXT NOT NULL, target BLOB,
    review TEXT UNIQUE, held INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'active',
    retain_until INTEGER,
    local_purged INTEGER NOT NULL DEFAULT 0, review_purged INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (owner, identifier)
) WITHOUT ROWID"""


class Revocations:
    """The live ledger is deliberately outside vault snapshots and restores."""

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        self._uri = self.path.as_uri() + "?mode=rw"
        self._inode = self._current_inode()
        self._read_pid = os.getpid()
        self._read_lock = threading.Lock()
        self._idle: list[sqlite3.Connection] = []
        self._closed = False
        try:
            with self._database() as connection:
                self.realm = self._read_realm(connection)
                if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise GatewayError(503, "revocations_unavailable")
                self._verify_schema(connection)
                version, = connection.execute("PRAGMA user_version").fetchone()
            if version < 3:
                with self._database(write=True) as connection:
                    version, = connection.execute("PRAGMA user_version").fetchone()
                    if version < 3:
                        self._upgrade_approval_schema(connection)
                        connection.execute(FILE_LIFECYCLE_SCHEMA)
                        connection.execute("CREATE INDEX IF NOT EXISTS file_holds ON file_lifecycle "
                                           "(owner, identifier, review) WHERE held = 1")
                        connection.execute("CREATE INDEX IF NOT EXISTS file_retention_due ON file_lifecycle "
                                           "(owner, retain_until, identifier) "
                                           "WHERE held = 0 AND state IN ('active', 'deleting')")
                        connection.execute("PRAGMA user_version = 3")
                    self._verify_schema(connection)
        except GatewayError:
            self.close()
            raise

    @classmethod
    def initialize(cls, path: Path):
        target = Path(path).absolute()
        try:
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(descriptor)
        except FileExistsError:
            raise GatewayError(409, "revocations_already_exist") from None
        except OSError:
            raise GatewayError(503, "revocations_unavailable") from None
        try:
            with closing(sqlite3.connect(target)) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "CREATE TABLE realm (id INTEGER PRIMARY KEY CHECK (id = 1), identifier TEXT NOT NULL)"
                )
                connection.execute("CREATE TABLE revoked (credential TEXT PRIMARY KEY NOT NULL)")
                cls._upgrade_approval_schema(connection)
                connection.execute("INSERT INTO realm VALUES (1, ?)", (os.urandom(16).hex(),))
        except sqlite3.Error:
            target.unlink(missing_ok=True)
            raise GatewayError(503, "revocations_unavailable") from None
        return cls(target)

    def _current_inode(self) -> tuple[int, int]:
        try:
            status = self.path.lstat()
            if not stat.S_ISREG(status.st_mode) or os.name == "posix" and status.st_mode & 0o077:
                raise OSError
            return status.st_dev, status.st_ino
        except OSError:
            raise GatewayError(503, "revocations_unavailable") from None

    def _check_inode(self) -> None:
        if self._read_pid != os.getpid():
            raise GatewayError(503, "revocations_unavailable")
        try:
            if not self._closed and self._current_inode() == self._inode:
                return
        except GatewayError:
            pass
        self.close()
        raise GatewayError(503, "revocations_unavailable")

    def close(self) -> None:
        # SQLite handles and their native locks belong to the creating process.
        if self._read_pid != os.getpid():
            return
        with self._read_lock:
            self._closed = True
            stale, self._idle = self._idle, []
        for connection in stale:
            connection.close()

    @contextmanager
    def _read_connection(self):
        with self._read_lock:
            connection = self._idle.pop() if self._idle else None
        if connection is None:
            connection = sqlite3.connect(self._uri, uri=True, timeout=5, check_same_thread=False)
            try:
                connection.execute("PRAGMA query_only = ON")
            except sqlite3.Error:
                connection.close()
                raise
        healthy = True
        try:
            yield connection
        except sqlite3.Error:
            healthy = False
            raise
        finally:
            with self._read_lock:
                if healthy and not self._closed and len(self._idle) < MAX_IDLE_READS:
                    self._idle.append(connection)
                    connection = None
            if connection is not None:
                connection.close()

    @contextmanager
    def _database(self, *, write: bool = False):
        try:
            self._check_inode()
            lease = (closing(sqlite3.connect(self._uri, uri=True, timeout=5)) if write
                     else self._read_connection())
            with lease as connection, connection:
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield connection
                self._check_inode()
        except (OSError, sqlite3.Error):
            raise GatewayError(503, "revocations_unavailable") from None

    @staticmethod
    def _read_realm(connection) -> str:
        row = connection.execute("SELECT identifier FROM realm WHERE id = 1").fetchone()
        if row is None or not isinstance(row[0], str) or REALM.fullmatch(row[0]) is None:
            raise GatewayError(503, "revocations_unavailable")
        return row[0]

    def assert_current(self) -> None:
        with self._database() as connection:
            if self._read_realm(connection) != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            self._verify_schema(connection)

    @contextmanager
    def file_authority(self, *, write: bool = False):
        with self._database(write=write) as connection:
            self._check_realm(connection, self.realm)
            if write:
                connection.execute("PRAGMA secure_delete = ON")
            yield connection

    def blocked_file(self, owner: bytes, identifier: str) -> bool:
        with self.file_authority() as connection:
            return connection.execute(
                "SELECT 1 FROM file_lifecycle WHERE owner = ? AND identifier = ? AND state != 'active'",
                (owner, identifier),
            ).fetchone() is not None

    def erased_review(self, identifier: str) -> bool:
        with self.file_authority() as connection:
            return connection.execute(
                "SELECT 1 FROM file_lifecycle WHERE review = ? AND state IN ('deleting', 'deleted')", (identifier,),
            ).fetchone() is not None

    def held_files(self):
        with self.file_authority() as db:
            return set(db.execute("SELECT owner, identifier FROM file_lifecycle WHERE held = 1"))

    def held_reviews(self):
        with self.file_authority() as db:
            return {identifier for identifier, in db.execute(
                "SELECT review FROM file_lifecycle WHERE held = 1 AND review IS NOT NULL",
            )}

    def scrub_restored_files(self, vault_path: Path, reviews_path: Path | None = None):
        """Remove tombstoned records from unpublished content snapshots."""
        with self.file_authority() as authority:
            rows = authority.execute("SELECT owner, identifier, review FROM file_lifecycle WHERE state IN ('deleting', 'deleted')")
            with closing(sqlite3.connect(vault_path)) as vault, vault:
                vault.execute("PRAGMA secure_delete = ON")
                if reviews_path is None:
                    vault.executemany("DELETE FROM entries WHERE scope = ? AND kind IN ('file', 'file_reference') AND identifier = ?",
                                      ((owner, identifier) for owner, identifier, _ in rows))
                else:
                    with closing(sqlite3.connect(reviews_path)) as review_db, review_db:
                        review_db.execute("PRAGMA secure_delete = ON")
                        for owner, identifier, review in rows:
                            vault.execute("DELETE FROM entries WHERE scope = ? AND kind IN ('file', 'file_reference') AND identifier = ?",
                                          (owner, identifier))
                            if review is not None:
                                review_db.execute("DELETE FROM reviews WHERE identifier = ?", (review,))

    @staticmethod
    def _verify_schema(connection) -> None:
        connection.execute("SELECT credential FROM revoked LIMIT 1")
        version, = connection.execute("PRAGMA user_version").fetchone()
        if version in (1, 2, 3):
            connection.execute("SELECT identifier FROM spent_approvals LIMIT 1")
        if version in (2, 3):
            connection.execute("SELECT identifier FROM review_versions LIMIT 1")
        elif version not in (0, 1):
            raise GatewayError(503, "revocations_unavailable")
        if version == 3:
            connection.execute("SELECT owner, identifier, retain_until FROM file_lifecycle LIMIT 1")

    def assert_active(self, realm: str, credential: str) -> None:
        with self._database() as connection:
            if self._read_realm(connection) != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            if realm != self.realm or CREDENTIAL_ID.fullmatch(credential) is None:
                raise GatewayError(401, "invalid_credential")
            self._check_credential(connection, credential)

    @staticmethod
    def _check_credential(connection, credential: str) -> None:
        if connection.execute("SELECT 1 FROM revoked WHERE credential = ?", (credential,)).fetchone():
            raise GatewayError(401, "credential_revoked")

    def revoke(self, credential: str) -> None:
        if CREDENTIAL_ID.fullmatch(credential) is None:
            raise GatewayError(400, "invalid_credential")
        with self._database(write=True) as connection:
            if self._read_realm(connection) != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            connection.execute("INSERT OR IGNORE INTO revoked VALUES (?)", (credential,))

    @staticmethod
    def _upgrade_approval_schema(connection) -> None:
        schema, = connection.execute("PRAGMA user_version").fetchone()
        if schema not in (0, 1, 2, 3):
            raise GatewayError(503, "revocations_unavailable")
        if schema == 0:
            connection.execute("CREATE TABLE spent_approvals (identifier TEXT PRIMARY KEY NOT NULL)")
        if schema < 2:
            connection.execute(
                "CREATE TABLE review_versions (identifier TEXT PRIMARY KEY NOT NULL, version INTEGER NOT NULL)"
            )
            connection.execute("PRAGMA user_version = 2")

    @staticmethod
    def _review_version(connection, identifier: str) -> int | None:
        schema, = connection.execute("PRAGMA user_version").fetchone()
        if schema in (0, 1):
            return None
        if schema not in (2, 3):
            raise GatewayError(503, "revocations_unavailable")
        row = connection.execute("SELECT version FROM review_versions WHERE identifier = ?", (identifier,)).fetchone()
        return row[0] if row is not None else None

    @staticmethod
    def _validate_approval(identifier: str, version: int | None) -> None:
        if (not isinstance(identifier, str) or CREDENTIAL_ID.fullmatch(identifier) is None
                or version is not None and (type(version) is not int or not 1 <= version <= MAX_REVIEW_VERSION)):
            raise GatewayError(400, "invalid_approval")

    def _check_realm(self, connection, realm: str) -> None:
        if self._read_realm(connection) != self.realm or realm != self.realm:
            raise GatewayError(503, "revocations_unavailable")

    def advance_version(self, realm: str, identifier: str, previous: int) -> int:
        self._validate_approval(identifier, previous)
        if previous is None:
            raise GatewayError(400, "invalid_approval")
        with self._database(write=True) as connection:
            self._check_realm(connection, realm)
            self._upgrade_approval_schema(connection)
            if connection.execute("SELECT 1 FROM spent_approvals WHERE identifier = ?", (identifier,)).fetchone():
                raise GatewayError(409, "approval_spent")
            next_version = max(previous, self._review_version(connection, identifier) or 0) + 1
            self._validate_approval(identifier, next_version)
            connection.execute("INSERT OR REPLACE INTO review_versions VALUES (?, ?)", (identifier, next_version))
        return next_version

    def assert_version(self, realm: str, identifier: str, version: int) -> None:
        self._validate_approval(identifier, version)
        with self._database() as connection:
            self._check_realm(connection, realm)
            if version is None or self._review_version(connection, identifier) != version:
                raise GatewayError(409, "approval_stale")

    def reserve_approval(self, realm: str, identifier: str, version: int | None = None,
                         *, credentials: tuple[tuple[str, int], ...] = ()) -> None:
        self._validate_approval(identifier, version)
        with self._database(write=True) as connection:
            self._check_realm(connection, realm)
            self._upgrade_approval_schema(connection)
            if self._review_version(connection, identifier) != version:
                raise GatewayError(409, "approval_stale")
            now = int(time.time())
            for credential, expires in credentials:
                if expires <= now:
                    raise GatewayError(401, "invalid_credential")
                self._check_credential(connection, credential)
            result = connection.execute("INSERT OR IGNORE INTO spent_approvals VALUES (?)", (identifier,))
            if result.rowcount != 1:
                raise GatewayError(409, "approval_spent")
