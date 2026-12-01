"""Offline credential and vault operations for an authorized local operator."""

import argparse
from contextlib import ExitStack, closing, contextmanager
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
from .security import CAPABILITIES, Revocations, Scope, Vault, issue_token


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
def _snapshot(source: Path, destination: Path):
    """Create a verified SQLite-consistent copy beside its eventual destination."""
    _private_input(source, code="invalid_database_file")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".kavach-recovery-", dir=destination.parent) as folder:
        stage = Path(folder) / "snapshot.db"
        descriptor = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)
        deadline = time.monotonic() + 30

        def progress(_status, _remaining, _total):
            if time.monotonic() >= deadline:
                raise GatewayError(503, "snapshot_timeout")

        source_uri = source.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True, timeout=5)) as src, closing(sqlite3.connect(stage)) as dst:
            src.backup(dst, pages=64, progress=progress, sleep=0.05)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise GatewayError(503, "snapshot_invalid")
        yield stage
        # The stage and any private SQLite sidecar are removed together.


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
    if not replace and any(path and (path.exists() or path.is_symlink()) for path in (destination, reviews_dest)):
        raise GatewayError(409, "destination_exists")
    if replace and destination.exists():
        previous = _operator_vault(destination, key, ledger)
        previous.verify()
        if reviews_dest is not None and reviews_dest.exists():
            _verify_reviews(reviews_dest, previous)
    elif replace and reviews_dest is not None and reviews_dest.exists():
        raise GatewayError(400, "invalid_restore_destination")
    if replace and (destination.is_symlink() or reviews_dest is not None and reviews_dest.is_symlink()):
        raise GatewayError(400, "invalid_database_file")
    source_key = key if backup or backup_key is None else _key(backup_key)
    with ExitStack() as resources:
        staged = resources.enter_context(_snapshot(source, destination))
        vault = _operator_vault(staged, source_key, ledger)
        if not hmac.compare_digest(key, source_key):
            vault.rotate_key(key)
        receipt = {"vault_rows": vault.verify()}
        copies = [(staged, destination)]
        if reviews_source is not None:
            staged_reviews = resources.enter_context(_snapshot(reviews_source, reviews_dest))
            receipt["review_rows"] = _verify_reviews(staged_reviews, vault)
            copies.append((staged_reviews, reviews_dest))
        ledger.assert_current()
        _publish(copies, replace=replace)
    return receipt


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    keygen = commands.add_parser("keygen", help="Write a private 32-byte key as hex.")
    keygen.add_argument("--output", type=Path, required=True)
    initialize = commands.add_parser("init-ledger", help="Initialize a new live revocation ledger.")
    initialize.add_argument("--revocations", type=Path, required=True)
    issue = commands.add_parser("issue", help="Write a qualified bearer credential to a private file.")
    for name in ("tenant", "matter", "session", "domain", "task", "actor"):
        issue.add_argument("--" + name, required=True)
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
        if name == "vault-rotate":
            command.add_argument("--new-key", type=Path, required=True)
        if name != "vault-rotate":
            command.add_argument("--reviews", type=Path)
        if name in ("vault-backup", "vault-restore"):
            command.add_argument("--backup", type=Path, required=True)
            command.add_argument("--review-backup", type=Path)
        if name == "vault-restore":
            command.add_argument("--backup-key", type=Path)
            command.add_argument("--replace", action="store_true",
                                 help="Replace already verified destinations while the gateway is stopped.")
    return parser


def _run(args) -> dict:
    if args.command == "keygen":
        _write_private(args.output, os.urandom(32).hex().encode("ascii") + b"\n")
        return {}
    if args.command == "init-ledger":
        Revocations.initialize(args.revocations)
        return {}
    ledger = Revocations(args.revocations)
    if args.command == "issue":
        identifier = os.urandom(16).hex()
        scope = Scope(
            args.tenant, args.matter, args.session, domain=args.domain, task=args.task,
            actor=args.actor, jti=identifier, capabilities=frozenset(args.capability),
        )
        token = issue_token(_key(args.signing_key), scope, ttl=args.ttl, revocations=ledger)
        _write_private(args.output, token.encode("ascii") + b"\n")
        return {"credential_id": identifier}
    if args.command == "revoke":
        ledger.revoke(args.credential_id)
        return {}
    key = _key(args.storage_key)
    if args.command in ("vault-backup", "vault-restore"):
        return _snapshot_command(args, ledger, key)
    if args.command == "vault-rotate":
        _distinct(args.db, args.revocations, args.storage_key, args.new_key)
        vault = _operator_vault(args.db, key, ledger)
        return {"rotated_rows": vault.rotate_key(_key(args.new_key))}
    _distinct(args.db, args.reviews, args.revocations, args.storage_key)
    vault = _operator_vault(args.db, key, ledger)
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
