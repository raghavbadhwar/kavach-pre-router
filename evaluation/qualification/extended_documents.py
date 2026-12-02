"""Verify extended document intake and deterministic file answers on loopback."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import httpx

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.documents import DOCX_TYPE

_PRIVATE = tuple(f"{part}-fixture@example.invalid" for part in ("hidden", "header", "footer", "footnote", "comment"))
_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def docx_fixture():
    """Build a ZIP/XML fixture with a hidden body run and four auxiliary parts."""
    body = (
        "<w:body><w:p><w:r><w:t>Proposed payment: INR 4140.</w:t></w:r></w:p>"
        f"<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>Private email: {_PRIVATE[0]}</w:t></w:r></w:p></w:body>"
    )
    parts = {
        "word/document.xml": f'<w:document xmlns:w="{_WORD}">{body}</w:document>',
    }
    for (name, tag), value in zip(
        (("header1", "hdr"), ("footer1", "ftr"), ("footnotes", "footnotes"), ("comments", "comments")),
        _PRIVATE[1:], strict=True,
    ):
        parts[f"word/{name}.xml"] = (
            f'<w:{tag} xmlns:w="{_WORD}"><w:p><w:r><w:t>Private email: {value}</w:t></w:r></w:p></w:{tag}>'
        )
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in parts.items():
            archive.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)
    return buffer.getvalue()


def upload(client, headers, filename, media_type, source):
    return client.post("/v1/files", headers=headers, data={"purpose": "user_data"},
                       files={"file": (filename, source, media_type)})


def _verify_file(client, headers, provider, filename, media_type, source, amount, private):
    before = len(provider.requests)
    start = perf_counter_ns()
    saved = upload(client, headers, filename, media_type, source)
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
    assert saved.status_code == 200, f"File upload failed with HTTP {saved.status_code}"
    assert len(provider.requests) == before + 1
    request = provider.requests[-1]
    assert request["method"] == "POST" and request["path"] == "/v1/files"
    assert b'filename="document.txt"' in request["body"]
    assert filename.encode() not in request["body"] and source not in request["body"]
    assert all(value.encode() not in request["body"] for value in private)
    provider_id, text = next(reversed(provider.files.items()))
    expected = {"currency": "INR", "proposed_payment": amount}
    assert json.loads(text) == expected

    identifier = saved.json()["id"]
    reply = client.get("/v1/files/" + identifier + "/content", headers=headers)
    assert reply.status_code == 200 and reply.content == source
    answer = client.post("/v1/responses", headers=headers, json={
        "model": "kavach-echo", "input": [{"role": "user", "content": [
            {"type": "input_file", "file_id": identifier},
        ]}],
    })
    assert answer.status_code == 200
    body = answer.json()
    assert body["kavach_verification"]["state"] == "model_confirmed"
    assert json.loads(body["output"][0]["content"][0]["text"]) == expected
    wire = provider.requests[-1]["body"]
    assert provider_id.encode() in wire and identifier.encode() not in wire
    assert all(value.encode() not in wire for value in private)

    provider.forced_text = json.dumps({"currency": "INR", "proposed_payment": amount + 1})
    try:
        corrected = client.post("/v1/chat/completions", headers=headers, json={
            "model": "kavach-echo", "stream": True, "messages": [{"role": "user", "content": [
                {"type": "file", "file": {"file_id": identifier}},
            ]}],
        })
    finally:
        provider.forced_text = None
    assert corrected.status_code == 200
    assert corrected.headers["X-Kavach-Verification"] == "buffered-locally-corrected"
    fragments = []
    for line in corrected.text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            packet = json.loads(line[6:])
            fragments.extend(choice["delta"].get("content", "") for choice in packet["choices"])
    assert json.loads("".join(fragments)) == expected
    assert json.loads(provider.requests[-1]["body"])["stream"] is False

    return {"document_sha256": hashlib.sha256(source).hexdigest(), "upload_ms": round(elapsed_ms, 3),
            "provider_projection": expected, "reversible_original": True, "model_confirmed": True,
            "buffered_local_correction": True, "provider_requests": len(provider.requests) - before,
            "fixture_annotations_exposed": 0}


def run(documents, *, tessdata=None):
    options = {"KAVACH_OCR_TESSDATA_DIR": str(tessdata), "KAVACH_OCR_LANGUAGE": "eng"} if tessdata else {}
    with TemporaryDirectory(prefix="kavach-extended-documents-") as temporary, fixture_provider() as local, \
            fixture_provider() as external, qualified_gateway(Path(temporary), local, external, extra_env=options) as (
                url, tokens, _
            ), httpx.Client(base_url=url, trust_env=False, timeout=25) as client:
        auth = {"Authorization": "Bearer " + tokens("banking", "payment-summary", "offline-test", {"submit", "reveal"})}
        results = [_verify_file(client, auth, local, *item) for item in documents]
        assert not external.requests
    return {"documents": results, "external_provider_requests": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-scan", type=Path, required=True,
                        help="Image-only English fixture with proposed payment INR 6130.")
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run([
        ("private-docx-fixture.docx", DOCX_TYPE, docx_fixture(), 4140, _PRIVATE),
        ("private-scan-fixture.pdf", "application/pdf", args.synthetic_scan.read_bytes(), 6130,
         ("Private note", "fictional review intake")),
    ], tessdata=args.tessdata)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
