"""Independent revocation state for qualification credentials."""

import os
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3

from .errors import GatewayError


REALM = re.compile(r"[0-9a-f]{32}")
CREDENTIAL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")


class Revocations:
    """The live ledger is deliberately outside vault snapshots and restores."""

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        with self._database() as connection:
            self.realm = self._read_realm(connection)
            if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise GatewayError(503, "revocations_unavailable")
            self._verify_schema(connection)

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
                connection.execute("CREATE TABLE spent_approvals (identifier TEXT PRIMARY KEY NOT NULL)")
                connection.execute("PRAGMA user_version = 1")
                connection.execute("INSERT INTO realm VALUES (1, ?)", (os.urandom(16).hex(),))
        except sqlite3.Error:
            target.unlink(missing_ok=True)
            raise GatewayError(503, "revocations_unavailable") from None
        return cls(target)

    @contextmanager
    def _database(self, *, write: bool = False):
        try:
            if not self.path.is_file() or self.path.is_symlink():
                raise OSError
            if os.name == "posix" and self.path.stat().st_mode & 0o077:
                raise OSError
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)) as connection, connection:
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield connection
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

    @staticmethod
    def _verify_schema(connection) -> None:
        connection.execute("SELECT credential FROM revoked LIMIT 1")
        version, = connection.execute("PRAGMA user_version").fetchone()
        if version == 1:
            connection.execute("SELECT identifier FROM spent_approvals LIMIT 1")
        elif version != 0:
            raise GatewayError(503, "revocations_unavailable")

    def assert_active(self, realm: str, credential: str) -> None:
        with self._database() as connection:
            if self._read_realm(connection) != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            if realm != self.realm or CREDENTIAL_ID.fullmatch(credential) is None:
                raise GatewayError(401, "invalid_credential")
            if connection.execute("SELECT 1 FROM revoked WHERE credential = ?", (credential,)).fetchone():
                raise GatewayError(401, "credential_revoked")

    def revoke(self, credential: str) -> None:
        if CREDENTIAL_ID.fullmatch(credential) is None:
            raise GatewayError(400, "invalid_credential")
        with self._database(write=True) as connection:
            if self._read_realm(connection) != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            connection.execute("INSERT OR IGNORE INTO revoked VALUES (?)", (credential,))

    def reserve_approval(self, realm: str, identifier: str) -> None:
        if not isinstance(identifier, str) or CREDENTIAL_ID.fullmatch(identifier) is None:
            raise GatewayError(400, "invalid_approval")
        with self._database(write=True) as connection:
            if self._read_realm(connection) != self.realm or realm != self.realm:
                raise GatewayError(503, "revocations_unavailable")
            version, = connection.execute("PRAGMA user_version").fetchone()
            if version == 0:
                # Early ledgers stored only revoked credentials and had no approvals.
                connection.execute("CREATE TABLE spent_approvals (identifier TEXT PRIMARY KEY NOT NULL)")
                connection.execute("PRAGMA user_version = 1")
            elif version != 1:
                raise GatewayError(503, "revocations_unavailable")
            result = connection.execute("INSERT OR IGNORE INTO spent_approvals VALUES (?)", (identifier,))
            if result.rowcount != 1:
                raise GatewayError(409, "approval_spent")
