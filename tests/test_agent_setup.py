import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup-kavach.sh"


def run_setup(tmp_path, *args, home=None):
    env = os.environ.copy()
    env["KAVACH_VENV"] = str(Path(sys.executable).parent.parent)
    if home is not None:
        env["HOME"] = str(home)
    return subprocess.run(
        ["bash", str(SETUP), "--data-dir", str(tmp_path / "data"), "--no-install",
         "--external-local", *args],
        cwd="/", env=env, text=True, capture_output=True,
    )


def test_codex_config_merges_existing_toml_and_makes_non_overwriting_backup(tmp_path):
    config = tmp_path / "host" / "config.toml"
    config.parent.mkdir()
    original = '[mcp_servers.other]\ncommand = "other-agent"\nargs = []\n'
    config.write_text(original)

    result = run_setup(tmp_path, "--agent", "codex", "--agent-config", str(config))
    assert result.returncode == 0, result.stderr
    assert config.with_name("config.toml.bak").read_text() == original
    text = config.read_text()
    assert '[mcp_servers.other]' in text
    assert '[mcp_servers.kavach]' in text
    assert f'command = "{tmp_path}/data/kavach"' in text
    assert 'args = ["mcp"]' in text
    assert "api_key" not in text.lower()

    # The configured host can start MCP without inheriting the setup shell.
    ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    reply = subprocess.run([tmp_path / "data/kavach", "mcp"], cwd="/", text=True, input=ping + "\n",
                           env={"PATH": os.environ["PATH"]}, timeout=15, capture_output=True, check=True)
    assert json.loads(reply.stdout) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert (tmp_path / "data/venv.path").stat().st_mode & 0o777 == 0o600

    before = config.read_text()
    second = run_setup(tmp_path, "--agent", "codex", "--agent-config", str(config))
    assert second.returncode == 0, second.stderr
    assert config.read_text() == before
    assert not config.with_name("config.toml.bak.1").exists()


def test_claude_json_merges_and_preserves_existing_configuration(tmp_path):
    config = tmp_path / "claude.json"
    original = {"theme": "dark", "mcpServers": {"existing": {"command": "kept", "args": []}}}
    config.write_text(json.dumps(original))
    result = run_setup(tmp_path, "--agent", "claude", "--agent-config", str(config))
    assert result.returncode == 0, result.stderr
    assert json.loads(config.with_name("claude.json.bak").read_text()) == original
    merged = json.loads(config.read_text())
    assert merged["theme"] == "dark"
    assert merged["mcpServers"]["existing"] == original["mcpServers"]["existing"]
    assert merged["mcpServers"]["kavach"] == {
        "command": str(tmp_path / "data" / "kavach"), "args": ["mcp"]
    }
    assert config.stat().st_mode & 0o777 == 0o600


def test_conflicting_native_entry_is_refused_without_replacing_fixture(tmp_path):
    config = tmp_path / "codex.toml"
    original = '[mcp_servers.kavach]\ncommand = "other"\nargs = []\n'
    config.write_text(original)
    result = run_setup(tmp_path, "--agent", "codex", "--agent-config", str(config))
    assert result.returncode != 0
    assert config.read_text() == original
    assert not config.with_name("codex.toml.bak").exists()


def test_hermes_writes_copyable_config_without_host_config_mutation(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    result = run_setup(tmp_path, "--agent", "hermes", home=home)
    assert result.returncode == 0, result.stderr
    assert not list(home.iterdir())
    config = json.loads((tmp_path / "data" / "agent-configs" / "hermes-mcp.json").read_text())
    assert config["mcpServers"]["kavach"] == {
        "command": str(tmp_path / "data" / "kavach"), "args": ["mcp"]
    }
    assert "api_key" not in json.dumps(config).lower()


def test_ner_assets_path_persists_on_rotation_and_can_be_changed(tmp_path):
    assets_a, assets_b = tmp_path / "ner a", tmp_path / "ner b"
    assets_a.mkdir()
    assets_b.mkdir()
    first = run_setup(tmp_path, "--ner-assets", str(assets_a))
    assert first.returncode == 0, first.stderr
    data = tmp_path / "data"
    launcher = (data / "kavach").read_text()
    assert 'export KAVACH_ASSIST_NER_DIR' in launcher
    assert (data / "ner-assets.path").read_text().strip() == str(assets_a.resolve())

    second = run_setup(tmp_path)
    assert second.returncode == 0, second.stderr
    assert (data / "ner-assets.path").read_text().strip() == str(assets_a.resolve())
    third = run_setup(tmp_path, "--ner-assets", str(assets_b))
    assert third.returncode == 0, third.stderr
    assert (data / "ner-assets.path").read_text().strip() == str(assets_b.resolve())


def test_agent_config_requires_explicit_host_format(tmp_path):
    result = run_setup(tmp_path, "--agent-config", str(tmp_path / "config.json"))
    assert result.returncode == 2
    assert "--agent-config requires --agent" in result.stderr


def test_with_ner_cannot_be_combined_with_no_install(tmp_path):
    result = run_setup(tmp_path, "--with-ner")
    assert result.returncode == 2
    assert "omit --no-install" in result.stderr
