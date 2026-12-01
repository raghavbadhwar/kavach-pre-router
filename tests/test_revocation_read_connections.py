"""A warm process must enforce the latest committed live revocation ledger."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Barrier

import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations


def test_warm_read_reuses_connection_and_sees_separate_process_revoke(tmp_path, monkeypatch):
    ledger = Revocations.initialize(tmp_path / "live.db")
    credential = "fixture-credential"
    opens = []
    connect = sqlite3.connect

    def traced_open(*args, **kwargs):
        opens.append(args[0])
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", traced_open)
    for _ in range(3):
        ledger.assert_active(ledger.realm, credential)
    assert len(opens) < 2

    child = (
        "from pathlib import Path; import sys; "
        "from kavach_prerouter.revocations import Revocations; "
        "Revocations(Path(sys.argv[1])).revoke(sys.argv[2])"
    )
    subprocess.run([sys.executable, "-c", child, str(ledger.path), credential], check=True, timeout=15)
    with pytest.raises(GatewayError, match="credential_revoked"):
        ledger.assert_active(ledger.realm, credential)
    ledger.close()


def test_replacement_of_warm_ledger_inode_is_a_closed_gate(tmp_path):
    ledger = Revocations.initialize(tmp_path / "live.db")
    credential = "fixture-credential"
    older = tmp_path / "historical.db"
    with closing(sqlite3.connect(ledger.path)) as current, closing(sqlite3.connect(older)) as history:
        current.backup(history)
    older.chmod(0o600)

    ledger.assert_active(ledger.realm, credential)
    ledger.revoke(credential)
    with pytest.raises(GatewayError, match="credential_revoked"):
        ledger.assert_active(ledger.realm, credential)
    os.replace(older, ledger.path)
    with pytest.raises(GatewayError, match="revocations_unavailable"):
        ledger.assert_active(ledger.realm, credential)


def test_replacement_during_read_cannot_return_active_status(tmp_path, monkeypatch):
    ledger = Revocations.initialize(tmp_path / "live.db")
    replacement = Revocations.initialize(tmp_path / "replacement.db")
    old_read = ledger._read_realm

    def replace_after_read(connection):
        realm = old_read(connection)
        os.replace(replacement.path, ledger.path)
        return realm

    monkeypatch.setattr(ledger, "_read_realm", replace_after_read)
    with pytest.raises(GatewayError, match="revocations_unavailable"):
        ledger.assert_active(ledger.realm, "fixture-credential")


@pytest.mark.skipif(not hasattr(os, "fork"), reason="This check covers inherited POSIX SQLite handles.")
def test_forked_process_must_open_its_own_live_ledger(tmp_path):
    child_script = """
import os
from pathlib import Path
import sys
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations

ledger = Revocations.initialize(Path(sys.argv[1]))
pid = os.fork()
if pid == 0:
    try:
        ledger.assert_active(ledger.realm, 'fixture')
    except GatewayError as exc:
        if exc.code != 'revocations_unavailable':
            os._exit(2)
    else:
        os._exit(3)
    with_fresh_connection = Revocations(ledger.path)
    with_fresh_connection.assert_active(ledger.realm, 'fixture')
    with_fresh_connection.close()
    os._exit(0)
_, status = os.waitpid(pid, 0)
raise SystemExit(os.waitstatus_to_exitcode(status))
"""
    subprocess.run([sys.executable, "-c", child_script, str(tmp_path / "live.db")], check=True, timeout=15)


@pytest.mark.skipif(not Path("/proc/self/fd").exists(), reason="This check enumerates local synthetic file descriptors.")
def test_parallel_checks_retain_a_bounded_number_of_idle_connections(tmp_path):
    ledger = Revocations.initialize(tmp_path / "live.db")
    gate = Barrier(12)

    def check(_):
        with ledger._database() as connection:
            assert ledger._read_realm(connection) == ledger.realm
            gate.wait(timeout=5)

    def live_descriptors():
        paths = []
        for descriptor in Path("/proc/self/fd").iterdir():
            try:
                paths.append(os.readlink(descriptor))
            except FileNotFoundError:
                continue
        return sum(path == str(ledger.path) for path in paths)

    with ThreadPoolExecutor(max_workers=12) as executor:
        assert len(list(executor.map(check, range(12)))) == 12
    assert 1 <= live_descriptors() <= 4
    ledger.close()
    assert live_descriptors() == 0
