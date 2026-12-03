"""Offline credential and vault operations for an authorized local operator."""

import argparse
from contextlib import closing, contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

from .errors import GatewayError
from .keywrap import open_storage_key, seal_storage_key
from .security import CAPABILITIES, POLICIES, Revocations, Scope, Vault, issue_token


def _private_input(path: Path, *, code: str) -> None:
    try:
        if not path.is_file() or path.is_symlink() or os.name == "posix" and path.stat().st_mode & 0o077:
            raise OSError
    except OSError:
        raise GatewayError(400, code) from None


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _write_private(path: Path, value: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".kavach-operator-", dir=path.parent) as directory:
        stage = Path(directory) / "secret"
        descriptor = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(value)
            output.flush()
            os.fsync(output.fileno())
        os.link(stage, path)
        _sync_directory(path.parent)


def _key(path: Path) -> bytes:
    _private_input(path, code="invalid_key_file")
    try:
        value = path.read_text(encoding="ascii").strip()
        if re.fullmatch(r"[0-9a-fA-F]{64}", value) is None:
            raise ValueError
        return bytes.fromhex(value)
    except (OSError, ValueError):
        raise GatewayError(400, "invalid_key_file") from None


def _distinct(*paths: Path | None) -> None:
    checked: list[Path] = []
    for path in paths:
        if path is None:
            continue
        if any(path.resolve() == item.resolve()
               or path.exists() and item.exists() and path.samefile(item) for item in checked):
            raise GatewayError(400, "overlapping_operator_paths")
        checked.append(path)


@contextmanager
def _consistent_pair(vault: Path, reviews: Path):
    """Hold one SQLite write reservation across both read snapshots."""
    for source in (vault, reviews):
        _private_input(source, code="invalid_database_file")
    vault_uri = vault.absolute().as_uri() + "?mode=rw"
    reviews_uri = reviews.absolute().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(vault_uri, uri=True, timeout=5)) as connection, connection:
        connection.execute("ATTACH DATABASE ? AS reviews", (reviews_uri,))
        connection.execute("BEGIN IMMEDIATE")
        yield


def _copy_snapshot(source: Path, stage: Path) -> None:
    _private_input(source, code="invalid_database_file")
    descriptor = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    deadline = time.monotonic() + 30

    def progress(_status, _remaining, _total):
        if time.monotonic() >= deadline:
            raise GatewayError(503, "snapshot_timeout")

    source_uri = source.absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source_uri, uri=True, timeout=5)) as src, closing(sqlite3.connect(stage)) as dst:
        src.backup(dst, pages=64, progress=progress, sleep=0.05)
        if dst.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
            raise GatewayError(503, "snapshot_invalid")
        if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise GatewayError(503, "snapshot_invalid")


@contextmanager
def _snapshot(source: Path, destination: Path):
    """Create a verified SQLite-consistent copy beside its eventual destination."""
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".kavach-recovery-", dir=destination.parent) as folder:
        stage = Path(folder) / "snapshot.db"
        _copy_snapshot(source, stage)
        yield stage
        # The stage and any private SQLite sidecar are removed together.


@contextmanager
def _pair_destination(vault: Path, reviews: Path):
    destination = vault.parent.absolute()
    if destination != reviews.parent.absolute():
        raise GatewayError(400, "pair_directory_required")
    if destination.exists() or destination.is_symlink():
        raise GatewayError(409, "destination_exists")
    _distinct(vault, reviews, _pair_manifest(vault))
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".kavach-recovery-", dir=destination.parent) as folder:
        staged = Path(folder) / "pair"
        staged.mkdir(mode=0o700)
        yield staged
        for path in staged.iterdir():
            with path.open("rb") as ready:
                os.fsync(ready.fileno())
        _sync_directory(staged)
        if destination.exists() or destination.is_symlink():
            raise GatewayError(409, "destination_exists")
        os.rename(staged, destination)
        _sync_directory(destination.parent)


def _pair_manifest(vault: Path) -> Path:
    return vault.with_name(vault.name + ".pair.json")


def _pair_receipt(vault: Path, reviews: Path, key: bytes) -> bytes:
    def digest(path):
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    fields = {"version": 1, "vault_sha256": digest(vault), "reviews_sha256": digest(reviews)}
    packed = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("ascii")
    fields["hmac_sha256"] = hmac.digest(key, b"kavach/backup-pair/v1\0" + packed, "sha256").hex()
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"


def _write_pair_manifest(vault: Path, reviews: Path, key: bytes):
    _write_private(_pair_manifest(vault), _pair_receipt(vault, reviews, key))


def _verify_pair_manifest(vault: Path, reviews: Path, key: bytes):
    manifest = _pair_manifest(vault)
    _private_input(manifest, code="snapshot_pair_mismatch")
    for database in (vault, reviews):
        for ending in ("-journal", "-wal", "-shm"):
            sidecar = database.with_name(database.name + ending)
            if sidecar.exists() or sidecar.is_symlink():
                raise GatewayError(400, "snapshot_pair_mismatch")
    with manifest.open("rb") as file:
        observed = file.read(512)
    if not hmac.compare_digest(observed, _pair_receipt(vault, reviews, key)):
        raise GatewayError(400, "snapshot_pair_mismatch")


def _snapshot_requires_pair(vault: Path) -> bool:
    with closing(sqlite3.connect(vault)) as connection:
        entry = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kavach_snapshot_pair'"
        ).fetchone()
    return entry is not None


def _publish(copies: list[tuple[Path, Path]], *, replace: bool) -> None:
    created = []
    try:
        for stage, target in copies:
            with stage.open("rb") as ready:
                os.fsync(ready.fileno())
            if replace:
                os.replace(stage, target)
            else:
                os.link(stage, target)
                created.append(target)
            _sync_directory(target.parent)
    except OSError:
        for target in created:
            target.unlink(missing_ok=True)
        raise


def _verify_reviews(path: Path, vault: Vault) -> int:
    from .review import ReviewQueue

    _private_input(path, code="invalid_database_file")
    return ReviewQueue(path, vault.review_key(), initialize=False).verify()


def _operator_vault(path: Path, key: bytes, ledger: Revocations) -> Vault:
    _private_input(path, code="invalid_database_file")
    return Vault(path, key, revocations=ledger, bind_ledger=False)


def _paired_snapshot(source: Path, source_reviews: Path, destination: Path, destination_reviews: Path,
                     key: bytes, source_key: bytes, ledger: Revocations, *, backup: bool) -> dict:
    with _pair_destination(destination, destination_reviews) as staged:
        staged_vault = staged / destination.name
        staged_reviews = staged / destination_reviews.name
        with _consistent_pair(source, source_reviews):
            _copy_snapshot(source, staged_vault)
            _copy_snapshot(source_reviews, staged_reviews)
            if not backup:
                vault = _operator_vault(staged_vault, source_key, ledger)
                _verify_pair_manifest(source, source_reviews, vault.review_key())
        if backup:
            vault = _operator_vault(staged_vault, source_key, ledger)
        with closing(sqlite3.connect(staged_vault)) as connection, connection:
            if backup:
                connection.execute("CREATE TABLE IF NOT EXISTS kavach_snapshot_pair (version INTEGER)")
            else:
                connection.execute("DROP TABLE IF EXISTS kavach_snapshot_pair")
        if not hmac.compare_digest(key, source_key):
            vault.rotate_key(key)
        if not backup:
            ledger.scrub_restored_files(staged_vault, staged_reviews)
        receipt = {"vault_rows": vault.verify(), "review_rows": _verify_reviews(staged_reviews, vault)}
        if backup:
            _write_pair_manifest(staged_vault, staged_reviews, vault.review_key())
        ledger.assert_current()
    return receipt


def _snapshot_command(args, ledger: Revocations, key: bytes) -> dict:
    paths = (args.db, args.backup, args.reviews, args.review_backup, ledger.path)
    _distinct(*paths, args.storage_key)
    backup_key = getattr(args, "backup_key", None)
    if backup_key is not None:
        _distinct(*paths, backup_key)
    if (args.reviews is None) != (args.review_backup is None):
        raise GatewayError(400, "review_snapshot_paths_required")
    backup = args.command == "vault-backup"
    replace = getattr(args, "replace", False)
    source, destination = (args.db, args.backup) if backup else (args.backup, args.db)
    reviews_source, reviews_dest = ((args.reviews, args.review_backup) if backup
                                  else (args.review_backup, args.reviews))
    backup_wrapper = getattr(args, "backup_wrapping_key", None)
    if backup_wrapper is not None and backup_key is None:
        raise GatewayError(400, "backup_key_required")
    source_key = key if backup or backup_key is None else (
        _key(backup_key) if backup_wrapper is None else open_storage_key(backup_key, backup_wrapper))
    if reviews_source is not None:
        if replace:
            raise GatewayError(400, "pair_directory_required")
        return _paired_snapshot(source, reviews_source, destination, reviews_dest, key, source_key, ledger,
                                backup=backup)
    if not replace and (destination.exists() or destination.is_symlink()):
        raise GatewayError(409, "destination_exists")
    if destination.is_symlink():
        raise GatewayError(400, "invalid_database_file")
    if replace and destination.exists():
        _operator_vault(destination, key, ledger).verify()
    with _snapshot(source, destination) as staged:
        if _snapshot_requires_pair(staged):
            raise GatewayError(400, "review_snapshot_paths_required")
        vault = _operator_vault(staged, source_key, ledger)
        if not hmac.compare_digest(key, source_key):
            vault.rotate_key(key)
        if not backup:
            ledger.scrub_restored_files(staged)
        receipt = {"vault_rows": vault.verify()}
        ledger.assert_current()
        _publish([(staged, destination)], replace=replace)
    return receipt


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    keygen = commands.add_parser("keygen", help="Write a private 32-byte key as hex.")
    keygen.add_argument("--output", type=Path, required=True)
    wrap = commands.add_parser("wrap-storage-key", help="Wrap an existing storage key for offline custody.")
    for option in ("storage-key", "wrapping-key", "output"):
        wrap.add_argument("--" + option, type=Path, required=True)
    initialize = commands.add_parser("init-ledger", help="Initialize a new live revocation ledger.")
    initialize.add_argument("--revocations", type=Path, required=True)
    issue = commands.add_parser("issue", help="Write a qualified bearer credential to a private file.")
    for name in ("tenant", "matter", "session", "domain", "task", "actor"):
        issue.add_argument("--" + name, required=True)
    issue.add_argument("--application", help="Authenticated application namespace.")
    issue.add_argument("--policy", default="ONPREM_ONLY", choices=sorted(POLICIES))
    issue.add_argument("--capability", action="append", required=True, choices=sorted(CAPABILITIES))
    issue.add_argument("--ttl", type=int, default=1800)
    for name in ("signing-key", "revocations", "output"):
        issue.add_argument("--" + name, type=Path, required=True)
    revoke = commands.add_parser("revoke", help="Revoke a credential in the live ledger.")
    revoke.add_argument("--revocations", type=Path, required=True)
    revoke.add_argument("--credential-id", required=True)
    for name in ("vault-verify", "vault-rotate", "vault-backup", "vault-restore"):
        command = commands.add_parser(name)
        for option in ("db", "storage-key", "revocations"):
            command.add_argument("--" + option, type=Path, required=True)
        command.add_argument("--wrapping-key", type=Path)
        if name == "vault-rotate":
            command.add_argument("--new-key", type=Path, required=True)
            command.add_argument("--new-wrapping-key", type=Path)
        if name != "vault-rotate":
            command.add_argument("--reviews", type=Path)
        if name in ("vault-backup", "vault-restore"):
            command.add_argument("--backup", type=Path, required=True)
            command.add_argument("--review-backup", type=Path)
        if name == "vault-restore":
            command.add_argument("--backup-key", type=Path)
            command.add_argument("--backup-wrapping-key", type=Path)
            command.add_argument("--replace", action="store_true",
                                 help="Replace already verified destinations while the gateway is stopped.")
    return parser


def _run(args) -> dict:
    if args.command == "keygen":
        _write_private(args.output, os.urandom(32).hex().encode("ascii") + b"\n")
        return {}
    if args.command == "wrap-storage-key":
        _distinct(args.storage_key, args.wrapping_key, args.output)
        _write_private(args.output, seal_storage_key(args.storage_key, args.wrapping_key))
        return {}
    if args.command == "init-ledger":
        Revocations.initialize(args.revocations)
        return {}
    ledger = Revocations(args.revocations)
    if args.command == "issue":
        identifier = os.urandom(16).hex()
        capabilities = frozenset(args.capability)
        scope = Scope(
            args.tenant, args.matter, args.session, policy=args.policy, domain=args.domain, task=args.task,
            actor=args.actor, jti=identifier, capabilities=capabilities, adviser="advise" in capabilities,
            application=args.application,
        )
        token = issue_token(_key(args.signing_key), scope, ttl=args.ttl, revocations=ledger)
        _write_private(args.output, token.encode("ascii") + b"\n")
        return {"credential_id": identifier}
    if args.command == "revoke":
        ledger.revoke(args.credential_id)
        return {}
    key = (_key(args.storage_key) if args.wrapping_key is None else
           open_storage_key(args.storage_key, args.wrapping_key))
    if args.command in ("vault-backup", "vault-restore"):
        return _snapshot_command(args, ledger, key)
    if args.command == "vault-rotate":
        _distinct(args.db, args.revocations, args.storage_key, args.new_key)
        vault = _operator_vault(args.db, key, ledger)
        replacement = (_key(args.new_key) if args.new_wrapping_key is None else
                       open_storage_key(args.new_key, args.new_wrapping_key))
        return {"rotated_rows": vault.rotate_key(replacement)}
    _distinct(args.db, args.reviews, args.revocations, args.storage_key)
    vault = _operator_vault(args.db, key, ledger)
    if _snapshot_requires_pair(args.db):
        if args.reviews is None:
            raise GatewayError(400, "review_snapshot_paths_required")
        with _consistent_pair(args.db, args.reviews):
            _verify_pair_manifest(args.db, args.reviews, vault.review_key())
            return {"vault_rows": vault.verify(), "review_rows": _verify_reviews(args.reviews, vault)}
    verified = {"vault_rows": vault.verify()}
    if args.reviews is not None:
        verified["review_rows"] = _verify_reviews(args.reviews, vault)
    return verified


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
    except GatewayError as error:
        print(error.code, file=sys.stderr)
        return 1
    except FileExistsError:
        print("destination_exists", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError):
        print("operator_unavailable", file=sys.stderr)
        return 1
    print(json.dumps({"operation": args.command, "status": "ok", **result}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
