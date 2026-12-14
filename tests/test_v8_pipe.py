"""The pipe enforces agent visibility and JSON Lines stays bounded and ordered."""
from io import BytesIO, TextIOWrapper
import json
import subprocess
import sys

import pytest

from kavach_prerouter import client
from tests.test_assist_sdk import assist, credential, EMAIL, TOKEN
from tests.test_privacy_client import Gateway, server


def line(text):
    return json.dumps({"prompt": text}) + "\n"


@pytest.mark.parametrize("agent", [True, False])
def test_private_stream_uses_real_gateway_one_message_at_a_time(tmp_path, agent):
    with assist(tmp_path) as (url, key, ledger, provider):
        token = tmp_path / "token"
        token.write_text(credential(key, ledger, reveal=not agent))
        token.chmod(0o600)
        args = ["pipe"] if agent else ["ask", "--jsonl"]
        cmd = [sys.executable, "-m", "kavach_prerouter.client", *args,
               "--gateway", url, "--token-file", str(token)]
        prompts = [f"Contact {EMAIL}\nRepeat.", "Please send 22 parcels.", f"Reply to {EMAIL}."]
        run = subprocess.run(cmd, input="".join(map(line, prompts)), text=True,
                             capture_output=True, timeout=25)
        assert run.returncode == 0 and not run.stderr
        replies = [json.loads(s)["answer"] for s in run.stdout.splitlines()]
        assert len(provider.requests) == len(prompts) == len(replies)
        for text, request, reply in zip(prompts, provider.requests, replies, strict=True):
            assert EMAIL.encode() not in request["body"]
            messages = json.loads(request["body"])["messages"]
            assert len(messages) == 2
            if agent:
                assert reply == messages[1]["content"] and EMAIL not in reply
                assert bool(TOKEN.search(reply)) == (EMAIL in text)
            else:
                assert reply == text


@pytest.mark.parametrize("bad", [
    b'{"prompt":"bad","prompt":"duplicate"}', b'{"prompt":"text","file":"unused"}',
    b'{"prompt":9}', b'{"prompt":""}', b'[]', b'\xff', b'{"prompt":"' + b'x'*65537 + b'"}',
    b' ' * (client._MCP_LINE_LIMIT + 1),
], ids=["duplicate", "extra", "number", "empty", "array", "encoding", "prompt-limit", "line-limit"])
def test_invalid_line_stops_before_subsequent_requests(tmp_path, monkeypatch, capsys, bad):
    raw = line("First").encode() + bad + b"\n" + line("Never dispatched").encode()
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(raw)))
    httpd, token, url = server(tmp_path)
    try:
        assert client.main(["pipe", "--gateway", url, "--token-file", str(token)]) == 2
        result = capsys.readouterr()
        assert json.loads(result.out) == {"answer": "A plain answer."}
        assert "First" not in result.err and "dispatched" not in result.err
        assert len(Gateway.received) == 1
        assert Gateway.received[0][1]["X-Kavach-Agent"] == "1"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_rotated_credentials_reloaded_and_revealed_agent_reply_rejected(tmp_path, monkeypatch, capsys):
    httpd, token, url = server(tmp_path)

    class Input(BytesIO):
        def readline(self, limit):
            if self.tell():
                token.write_text("replacement-token")
                Gateway.masked = False
            return super().readline(limit)

    try:
        monkeypatch.setattr("sys.stdin", TextIOWrapper(Input((line("A") + line("B") + line("C")).encode())))
        assert client.main(["pipe", "--gateway", url, "--token-file", str(token)]) == 2
        assert [request[1]["Authorization"] for request in Gateway.received] == [
            "Bearer synthetic-token", "Bearer replacement-token"]
        assert len(capsys.readouterr().out.splitlines()) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize("extra", [["other"], ["--file", "unused"]])
def test_explicit_stream_cannot_take_other_inputs(extra):
    with pytest.raises(SystemExit) as stopped:
        client.main(["ask", "--token-file", "unused", "--jsonl", *extra])
    assert stopped.value.code == 2
