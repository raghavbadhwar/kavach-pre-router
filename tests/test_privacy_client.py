import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from kavach_prerouter import client


class Gateway(BaseHTTPRequestHandler):
    received = []
    masked = True

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).received.append((self.path, dict(self.headers), body))
        payload = {"id": "chatcmpl-test", "choices": [{"message": {"role": "assistant", "content": "A plain answer."}}],
                   "kavach_verification": {"state": "masked" if type(self).masked else "revealed"}}
        encoded = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *args):
        pass


def server(tmp_path):
    Gateway.received = []
    Gateway.masked = True
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    token = tmp_path / "token"
    token.write_text("synthetic-token\n")
    token.chmod(0o600)
    return httpd, token, f"http://127.0.0.1:{httpd.server_port}"


def test_human_ask_accepts_restored_answer_and_returns_text(tmp_path):
    httpd, token, gateway = server(tmp_path)
    try:
        with client._client(gateway, token) as http:
            result = client._request(http, "hello", "private-model")
        path, headers, raw = Gateway.received[-1]
        assert path == "/v1/chat/completions"
        assert json.loads(raw) == {"model": "private-model", "messages": [{"role": "user", "content": "hello"}]}
        assert headers["Authorization"] == "Bearer synthetic-token"
        Gateway.masked = False
        with client._client(gateway, token) as http:
            assert client._request(http, "hello", "private-model") == "A plain answer."
        assert result == "A plain answer."
    finally:
        httpd.shutdown()


def test_document_upload_is_local_multipart(tmp_path):
    httpd, token, gateway = server(tmp_path)
    source = tmp_path / "note.txt"
    source.write_text("fictional source")
    try:
        with client._client(gateway, token) as http:
            client._request(http, "summarize", "private-model", source)
        path, headers, raw = Gateway.received[-1]
        assert path == "/internal/v1/assist/document"
        assert headers["Content-Type"].startswith("multipart/form-data;")
        assert b'name="purpose"' in raw and b"assistants" in raw
        assert b'name="prompt"' in raw and b"summarize" in raw
        assert b'name="model"' in raw and b"private-model" in raw
        assert b"fictional source" in raw
    finally:
        httpd.shutdown()


def test_mcp_tool_has_prompt_only_and_sets_agent_header(tmp_path, monkeypatch, capsys):
    httpd, token, gateway = server(tmp_path)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(
        '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"kavach_ask","arguments":{"prompt":"hi"}}}\n'))
    try:
        assert client._mcp(gateway, token, "private-model") is None
        reply = json.loads(capsys.readouterr().out)
        assert reply["result"]["isError"] is False
        assert reply["result"]["content"] == [{"type": "text", "text": "A plain answer."}]
        assert next(value for key, value in Gateway.received[-1][1].items()
                    if key.lower() == "x-kavach-agent") == "1"
        tool = client._TOOL
        assert tool["inputSchema"]["required"] == ["prompt"]
        assert set(tool["inputSchema"]["properties"]) == {"prompt"}
    finally:
        httpd.shutdown()


def test_mcp_rejects_restored_verification(tmp_path, monkeypatch, capsys):
    httpd, token, gateway = server(tmp_path)
    Gateway.masked = False
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(
        '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"kavach_ask","arguments":{"prompt":"hi"}}}\n'))
    try:
        client._mcp(gateway, token, "private-model")
        reply = json.loads(capsys.readouterr().out)
        assert reply["id"] == 7 and reply["error"]["message"] == "Kavach request failed"
    finally:
        httpd.shutdown()


def test_oversized_mcp_line_is_discarded_as_one_message(monkeypatch, capsys, tmp_path):
    httpd, token, gateway = server(tmp_path)
    valid = '{"jsonrpc":"2.0","id":8,"method":"ping"}\n'
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("x" * (client._MCP_LINE_LIMIT + 10) + "\n" + valid))
    try:
        client._mcp(gateway, token, "private-model")
        replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        assert len(replies) == 1 and replies[0]["id"] == 8 and replies[0]["result"] == {}
    finally:
        httpd.shutdown()


def test_mcp_reloads_rotated_token_and_recovers_from_invalid_file(monkeypatch, capsys, tmp_path):
    httpd, token, gateway = server(tmp_path)
    call = lambda ident: json.dumps({"jsonrpc": "2.0", "id": ident, "method": "tools/call",
                                     "params": {"name": "kavach_ask", "arguments": {"prompt": "hi"}}}) + "\n"

    class RotatingInput:
        def __init__(self):
            self.lines = [call(1), call(2), call(3), call(4)]
            self.index = 0

        def readline(self, size=-1):
            if self.index == 1:
                token.write_text("rotated-token\n")
                token.chmod(0o600)
            elif self.index == 2:
                token.chmod(0o644)
            elif self.index == 3:
                token.write_text("recovered-token\n")
                token.chmod(0o600)
            if self.index >= len(self.lines):
                return ""
            line = self.lines[self.index]
            self.index += 1
            return line

    monkeypatch.setattr("sys.stdin", RotatingInput())
    try:
        client._mcp(gateway, token, "private-model")
        replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        assert [reply["id"] for reply in replies] == [1, 2, 3, 4]
        assert ["result" in reply for reply in replies] == [True, True, False, True]
        auths = [headers.get("Authorization") for _, headers, _ in Gateway.received]
        assert auths == ["Bearer synthetic-token", "Bearer rotated-token", "Bearer recovered-token"]
    finally:
        httpd.shutdown()
