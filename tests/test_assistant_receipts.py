import base64
import json

import pytest

from kavach_prerouter.receipts import ReceiptSigner, verify


def test_receipt_signs_digests_without_scope_or_content_values():
    signer = ReceiptSigner(b"v" * 32)
    request = b'{"model":"private","messages":[]}'
    reply = "Assistant answer contains no hidden value.".encode()
    scope = ["realm-secret", "tenant-42", "matter-7", "session-9", "app", "actor", "policy", "domain", "task"]
    receipt = signer.issue(scope=scope, route="/v1/chat/completions", policy_digest="a" * 64,
                           destination="local-model", request_bytes=request, reply_bytes=reply, state="masked")
    encoded = json.dumps(receipt)
    assert "tenant-42" not in encoded and "matter-7" not in encoded
    assert "Assistant answer" not in encoded
    assert receipt["scope_sha256"] != __import__("hashlib").sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
    assert verify(receipt, signer.public_key, request_bytes=request, reply_bytes=reply)
    assert not verify(receipt, ReceiptSigner(b"x" * 32).public_key, request_bytes=request, reply_bytes=reply)
    assert not verify(receipt, signer.public_key, request_bytes=request + b"x", reply_bytes=reply)
    assert not verify(receipt, signer.public_key, request_bytes=request, reply_bytes=reply + b"x")


def test_tool_reply_requires_canonical_json_and_receipt_is_deterministic():
    signer = ReceiptSigner(b"v" * 32)
    kwargs = {"scope": ["r", "t"], "route": "/mcp", "policy_digest": "b" * 64,
              "destination": "local", "request_bytes": b"ask", "reply_bytes": b'{"name":"kavach_ask","arguments":{}}',
              "state": "masked"}
    first = signer.issue(**kwargs)
    assert first == signer.issue(**kwargs)
    assert verify(first, signer.public_key, request_bytes=kwargs["request_bytes"], reply_bytes=kwargs["reply_bytes"])
    assert not verify(first, signer.public_key, request_bytes=kwargs["request_bytes"],
                      reply_bytes=b'{ "name": "kavach_ask", "arguments": {} }')


def test_receipts_require_masked_state_and_reject_tampering():
    signer = ReceiptSigner(b"v" * 32)
    kwargs = {"scope": {"tenant": "secret"}, "route": "assist", "policy_digest": "c" * 64,
              "destination": "gateway", "request_bytes": b"request", "reply_bytes": b"plain response", "state": "masked"}
    receipt = signer.issue(**kwargs)
    altered = dict(receipt, destination="elsewhere")
    assert not verify(altered, signer.public_key, request_bytes=b"request", reply_bytes=b"plain response")
    with pytest.raises(ValueError):
        signer.issue(**{**kwargs, "state": "restored"})


def test_cli_verifies_independently_with_pinned_public_key(tmp_path, capsys):
    signer = ReceiptSigner(b"z" * 32)
    request, reply = b"wire request", b"masked answer"
    receipt = signer.issue(scope=["scope"], route="assist", policy_digest="d" * 64,
                           destination="local", request_bytes=request, reply_bytes=reply, state="masked")
    receipt_path, request_path, reply_path = (tmp_path / name for name in ("receipt.json", "request.bin", "reply.bin"))
    receipt_path.write_text(json.dumps(receipt))
    request_path.write_bytes(request)
    reply_path.write_bytes(reply)
    from kavach_prerouter.receipts import main
    assert main(["verify", "--receipt", str(receipt_path), "--public-key", signer.public_key,
                 "--request", str(request_path), "--reply", str(reply_path)]) == 0
    assert capsys.readouterr().out.strip() == "Receipt verified."
    assert main(["verify", "--receipt", str(receipt_path), "--public-key", base64.b64encode(b"x" * 32).decode(),
                 "--request", str(request_path), "--reply", str(reply_path)]) == 1
