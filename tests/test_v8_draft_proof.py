"""Run installed clients over loopback. Only OpenRouter's upstream response is simulated."""
from hashlib import sha256
import json
import os
import subprocess

import pytest

from kavach_prerouter import drafts, draft_proof
from kavach_prerouter.client import RequestError
from kavach_prerouter.receipts import ReceiptSigner, verify
from tests.test_assist_cloud import answer, connected
from tests.test_privacy_client import Gateway, server
from tests.test_setup_kavach import setup
from tests.test_v8_drafts import RECORD, OPENING, CLOSING


@pytest.fixture
def route(monkeypatch):
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", "example/fixture")
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", "example")


def test_installed_proof_matches_gateway_and_independent_provider_capture(tmp_path, monkeypatch, route):
    client_dir = tmp_path / "client"
    setup(client_dir, "--cloud", "--drafts-only")
    launcher = client_dir / "kavach"
    if compact := os.getenv("KAVACH_TEST_COMPACT_DIR"):
        monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", compact)
        if gliner := os.getenv("KAVACH_TEST_GLINER_DIR"):
            monkeypatch.setenv("KAVACH_ASSIST_GLINER_DIR", gliner)
    with connected(tmp_path, monkeypatch, extra_templates=drafts.templates()) as (api, auth, captures, replies, _):
        # The test gateway has its own signing key. Use its submit-only fixture token.
        (client_dir / "agent.token").write_text(auth()["Authorization"].removeprefix("Bearer "))

        def relay(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            response = api.request(self.command, self.path, content=raw, headers={
                name: self.headers[name] for name in ("X-Kavach-Agent", "Authorization", "Content-Type")
                if name in self.headers
            })
            self.send_response(response.status_code)
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

        monkeypatch.setattr(Gateway, "do_GET", relay, raising=False)
        monkeypatch.setattr(Gateway, "do_POST", relay)
        httpd, _, url = server(tmp_path)

        def invoke(*args):
            return subprocess.run([launcher, *args, "--gateway", url], text=True,
                                  capture_output=True, input=json.dumps(RECORD), timeout=20)

        try:
            key = invoke("receipt-key")
            assert key.returncode == 0 and not key.stderr and not captures
            pin = tmp_path / "pinned.pub"
            pin.write_text(key.stdout)
            wording = OPENING + "\n" + CLOSING
            for kind in ("update", "reminder", "confirmation"):
                replies.append(answer(wording))
                run = invoke("draft", kind, "--use-assistant", "--verify-with", str(pin))
                assert run.returncode == 0 and RECORD["recipient"] in run.stdout
                assert RECORD["recipient"] not in run.stderr and "80,000" not in run.stderr
                receipt = json.loads(run.stderr)
                assert verify(receipt, key.stdout.strip(), request_bytes=captures[-1].content,
                              reply_bytes=wording.encode())
                assert RECORD["recipient"].encode() not in captures[-1].content
            assert len(captures) == 3
            pin.write_text(ReceiptSigner(b"v" * 32).public_key)
            replies.append(answer(wording))
            refused = invoke("draft", "update", "--use-assistant", "--verify-with", str(pin))
            assert refused.returncode == 1 and not refused.stdout and "No verified wording" in refused.stderr
            assert RECORD["recipient"] not in refused.stderr and len(captures) == 4
            pin.write_text("not a public key")
            invalid = invoke("draft", "update", "--use-assistant", "--verify-with", str(pin))
            assert invalid.returncode == 1 and not invalid.stdout and len(captures) == 4
        finally:
            httpd.shutdown()
            httpd.server_close()


def test_even_valid_signature_must_bind_expected_public_exchange(tmp_path, route, capsys):
    signer = ReceiptSigner(b"z" * 32)
    pin = tmp_path / "key"
    pin.write_text(signer.public_key)
    instruction = drafts.public_instruction("update")
    check = draft_proof.checker(pin, instruction)
    body = {"model": "example/fixture", "messages": [
        {"role": "system", "content": draft_proof.PROMPT_INSTRUCTIONS},
        {"role": "user", "content": instruction}
    ], "provider": {"only": ["example"], "allow_fallbacks": False, "data_collection": "deny", "zdr": True},
            "store": False, "stream": False}
    wire = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
    fields = dict(scope=["test"], route="/v1/chat/completions", policy_digest="a" * 64, request_bytes=wire,
                  destination="https://openrouter.ai/api/v1/chat/completions (example)", state="masked",
                  reply_bytes=b"Here is an update.")
    for bad in (None, {}, dict(request_sha256=sha256(wire).hexdigest()), *[
        signer.issue(**dict(fields, **change)) for change in (
            dict(route="/other"), dict(destination="elsewhere"), dict(request_bytes=wire + b" "),
            dict(reply_bytes=b"Other wording."),
        )
    ]):
        with pytest.raises(RequestError):
            check(bad, fields["reply_bytes"].decode())
    assert capsys.readouterr().err == ""
