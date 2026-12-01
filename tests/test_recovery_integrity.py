"""Check paired recovery consistency and publication on local synthetic state."""

from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from kavach_prerouter import operator
from kavach_prerouter.errors import GatewayError


def database(path: Path, marker):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE contents (value TEXT)")
        connection.execute("INSERT INTO contents VALUES (?)", (marker,))
    path.chmod(0o600)


def test_paired_backup_reserves_both_sqlite_sources(tmp_path):
    vault = tmp_path / "vault.db"
    reviews = tmp_path / "reviews.db"
    database(vault, "vault")
    database(reviews, "reviews")

    with operator._consistent_pair(vault, reviews):
        for source in (vault, reviews):
            with closing(sqlite3.connect(source, timeout=0)) as connection:
                with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                    connection.execute("BEGIN IMMEDIATE")
                assert connection.execute("SELECT value FROM contents").fetchall()
            operator._copy_snapshot(source, tmp_path / (source.name + ".snapshot"))

    for source in (vault, reviews):
        with closing(sqlite3.connect(source, timeout=0)) as connection:
            connection.execute("BEGIN IMMEDIATE")


def test_pair_publication_is_one_atomic_rename(tmp_path, monkeypatch):
    destination = tmp_path / "new-state"
    calls = []
    rename = operator.os.rename

    def publish(staging, target):
        calls.append((set(path.name for path in staging.iterdir()), target))
        rename(staging, target)

    monkeypatch.setattr(operator.os, "rename", publish)
    with operator._pair_destination(destination / "vault.db", destination / "reviews.db") as staged:
        database(staged / "vault.db", "vault")
        database(staged / "reviews.db", "reviews")
        assert not destination.exists()

    assert calls == [({"vault.db", "reviews.db"}, destination)]
    assert set(path.name for path in destination.iterdir()) == {"vault.db", "reviews.db"}
    with pytest.raises(GatewayError, match="destination_exists"):
        with operator._pair_destination(destination / "vault.db", destination / "reviews.db"):
            pytest.fail("Existing operator data must remain in place.")


def test_second_copy_or_directory_publication_failure_leaves_no_partial_state(tmp_path, monkeypatch):
    destination = tmp_path / "new-state"
    with pytest.raises(OSError):
        with operator._pair_destination(destination / "vault.db", destination / "reviews.db") as staged:
            database(staged / "vault.db", "vault")
            raise OSError("synthetic companion storage failure")
    assert not destination.exists()

    def fail_publish(_source, _destination):
        raise OSError("synthetic final publication failure")

    monkeypatch.setattr(operator.os, "rename", fail_publish)
    with pytest.raises(OSError):
        with operator._pair_destination(destination / "vault.db", destination / "reviews.db") as staged:
            database(staged / "vault.db", "vault")
            database(staged / "reviews.db", "reviews")
    assert not destination.exists()


def test_snapshot_manifest_binds_both_exact_files(tmp_path):
    vault_a = tmp_path / "a-vault.db"
    vault_b = tmp_path / "b-vault.db"
    reviews_a = tmp_path / "a-reviews.db"
    reviews_b = tmp_path / "b-reviews.db"
    for path in (vault_a, vault_b, reviews_a, reviews_b):
        database(path, path.stem)
    key = b"a" * 32
    operator._write_pair_manifest(vault_a, reviews_a, key)
    operator._write_pair_manifest(vault_b, reviews_b, key)
    operator._verify_pair_manifest(vault_b, reviews_b, key)
    with pytest.raises(GatewayError, match="snapshot_pair_mismatch"):
        operator._verify_pair_manifest(vault_a, reviews_b, key)
    with pytest.raises(GatewayError, match="snapshot_pair_mismatch"):
        operator._verify_pair_manifest(vault_a, reviews_a, b"b" * 32)


def test_pair_manifest_verification_requires_self_contained_databases(tmp_path):
    vault = tmp_path / "vault.db"
    reviews = tmp_path / "reviews.db"
    database(vault, "vault")
    database(reviews, "reviews")
    key = b"a" * 32
    operator._write_pair_manifest(vault, reviews, key)
    (tmp_path / "reviews.db-wal").touch()
    with pytest.raises(GatewayError, match="snapshot_pair_mismatch"):
        operator._verify_pair_manifest(vault, reviews, key)


def test_verify_requires_review_companion_for_a_marked_vault_snapshot(tmp_path):
    from kavach_prerouter.security import Revocations, Vault

    ledger = Revocations.initialize(tmp_path / "revocations.db")
    key_path = tmp_path / "storage.key"
    operator._write_private(key_path, (b"a" * 32).hex().encode("ascii"))
    vault = tmp_path / "vault.db"
    Vault(vault, b"a" * 32, revocations=ledger)
    with closing(sqlite3.connect(vault)) as connection, connection:
        connection.execute("CREATE TABLE kavach_snapshot_pair (version INTEGER)")
    args = operator._parser().parse_args([
        "vault-verify", "--db", str(vault), "--storage-key", str(key_path), "--revocations", str(ledger.path),
    ])
    with pytest.raises(GatewayError, match="review_snapshot_paths_required"):
        operator._run(args)
