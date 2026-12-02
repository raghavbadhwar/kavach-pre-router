import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from zipfile import ZipFile

import httpx
import pytest
from pypdf import PdfReader, PdfWriter
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from kavach_prerouter.documents import DOCX_TYPE, resolve_file, retrieve, upload
from kavach_prerouter.errors import GatewayError


IDENTIFIER = "ABCPD1234A"
TOKEN = "<KAVACH_00000000000000000000000000000000>"


def docx(*, image=False):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        archive.writestr("word/document.xml", f"<w:document {ns}><w:body><w:p><w:r><w:t>Meeting notes</w:t>"
                         "</w:r></w:p></w:body></w:document>")
        archive.writestr("word/header1.xml", f"<w:hdr {ns}><w:tbl><w:tr><w:tc><w:p><w:r><w:rPr><w:vanish/></w:rPr>"
                         f"<w:t>Header PAN {IDENTIFIER}</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:hdr>")
        if image:
            archive.writestr("word/media/unknown.png", b"unsupported media")
    return buffer.getvalue()


def text_pdf(text):
    """Create a one-page text PDF without requiring a renderer in tests."""
    stream = f"BT /F1 14 Tf 10 40 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 90] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


class ScopedTestVault:
    def __init__(self):
        self.files = {}

    def apply_plan(self, scope, plan):
        def replace(value, _is_name):
            assert value == IDENTIFIER
            return TOKEN

        return plan.render(replace)

    def put_file(self, scope, record, *, protected_text=None):
        self.files[scope, "file-kavach"] = record
        return "file-kavach"

    def get_file(self, scope, file_id, *, renew_tokens=False):
        try:
            return self.files[scope, file_id]
        except KeyError:
            raise GatewayError(404, "file_not_found") from None


@pytest.fixture
def provider():
    calls = []
    result = {"id": "file-local-provider"}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()

    class Sender:
        async def request(self, scope, method, path, **kwargs):
            async with httpx.AsyncClient(trust_env=False) as client:
                return await client.request(method, f"http://127.0.0.1:{server.server_port}{path}", **kwargs)

    try:
        yield Sender(), calls, result
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


@pytest.fixture
def gateway(provider):
    sender, calls, result = provider
    vault = ScopedTestVault()

    async def api(request):
        scope = request.headers.get("test-tenant", "owner")
        try:
            if request.method == "POST":
                return JSONResponse(await upload(request, scope, vault, sender))
            return await retrieve(
                scope, request.path_params["file_id"],
                content=request.url.path.endswith("/content"), vault=vault, sender=sender,
            )
        except GatewayError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)

    app = Starlette(routes=[
        Route("/v1/files", api, methods=["POST"]),
        Route("/v1/files/{file_id}", api),
        Route("/v1/files/{file_id}/content", api),
    ])
    with TestClient(app) as client:
        yield client, calls, result, vault


@pytest.mark.parametrize(("suffix", "mime", "raw"), [
    ("txt", "text/plain", f"बोली {IDENTIFIER}".encode()),
    ("md", "text/markdown", f"# Bid\n{IDENTIFIER}\n".encode()),
    ("csv", "text/csv", f'column,pan\r\n"comma, sample",{IDENTIFIER}\r\n'.encode()),
    ("pdf", "application/pdf", text_pdf(f"Bid PAN: {IDENTIFIER}")),
    ("docx", DOCX_TYPE, docx()),
])
def test_files_round_trip_without_forwarding_source_bytes(gateway, suffix, mime, raw):
    client, calls, _, vault = gateway
    filename = f"bid-{IDENTIFIER}.{suffix}"
    created = client.post(
        "/v1/files", data={"purpose": "user_data"}, files={"file": (filename, raw, mime)},
    )
    assert created.status_code == 200, created.text
    metadata = created.json()
    assert metadata["filename"] == filename
    assert metadata["bytes"] == len(raw)
    assert len(calls) == 1
    path, wire = calls[0]
    assert path == "/v1/files"
    assert b'filename="document.txt"' in wire
    assert b"Content-Type: text/plain" in wire
    assert IDENTIFIER.encode() not in wire
    assert TOKEN.encode() in wire
    assert raw not in wire
    assert resolve_file("owner", metadata["id"], vault) == "file-local-provider"
    with pytest.raises(GatewayError):
        resolve_file("intruder", metadata["id"], vault)

    url = "/v1/files/" + metadata["id"]
    assert client.get(url).json() == metadata
    restored = client.get(url + "/content")
    assert restored.content == raw
    assert restored.headers["content-type"].split(";")[0] == mime
    assert restored.headers["cache-control"] == "no-store"
    assert client.get(url, headers={"test-tenant": "intruder"}).status_code == 404
    assert client.get(url + "/content", headers={"test-tenant": "intruder"}).status_code == 404
    assert len(calls) == 1


@pytest.mark.parametrize(("filename", "raw", "mime", "status"), [
    ("bad.docx", b"hello", "application/octet-stream", 422),
    ("embedded-media.docx", docx(image=True), DOCX_TYPE, 422),
    ("bad.pdf", b"%PDF-1.4\nbroken", "application/pdf", 422),
    ("blank.pdf", text_pdf(""), "application/pdf", 422),
    ("binary.txt", b"included\xffbinary", "text/plain", 422),
    ("control.txt", b"included\x00binary", "text/plain", 422),
    ("broken.csv", b'a,b\n"missing quote,b', "text/csv", 422),
    ("different.txt", b"plain text", "application/pdf", 415),
    ("sub/unsafe.txt", b"plain text", "text/plain", 400),
    ("large.txt", b"a" * (2 * 1024 * 1024 + 1), "text/plain", 413),
])
def test_rejects_unhandled_inputs_without_provider_call(gateway, filename, raw, mime, status):
    client, calls, _, _ = gateway
    response = client.post(
        "/v1/files", data={"purpose": "user_data"}, files={"file": (filename, raw, mime)},
    )
    assert response.status_code == status, response.text
    assert calls == []


def test_rejects_free_text_form_fields_and_unsafe_provider_ids(gateway):
    client, calls, result, _ = gateway
    files = {"file": ("bid.txt", b"synthetic bid", "text/plain")}
    unknown = client.post("/v1/files", data={"purpose": "user_data", "description": IDENTIFIER}, files=files)
    arbitrary = client.post("/v1/files", data={"purpose": IDENTIFIER}, files=files)
    assert unknown.status_code == arbitrary.status_code == 400
    assert calls == []

    result["id"] = "../" + IDENTIFIER
    bad = client.post("/v1/files", data={"purpose": "user_data"}, files=files)
    assert bad.status_code == 502
    assert IDENTIFIER not in bad.text
    assert len(calls) == 1


def test_rejects_truncated_and_encoded_multipart_without_provider_call(gateway):
    client, calls, _, _ = gateway
    headers = {"content-type": "multipart/form-data; boundary=kavach"}
    form = (
        b'--kavach\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nuser_data\r\n'
        b'--kavach\r\nContent-Disposition: form-data; name="file"; filename="bid.txt"\r\n'
        b'Content-Type: text/plain\r\n'
    )
    truncated = client.post("/v1/files", headers=headers, content=form + b"\r\nsynthetic\r\n--kavach\r\n")
    encoded = client.post(
        "/v1/files", headers=headers,
        content=form + b"Content-Transfer-Encoding: base64\r\n\r\nc3ludGhldGlj\r\n--kavach--\r\n",
    )
    assert truncated.status_code == 400
    assert encoded.status_code == 415
    assert calls == []


def test_rejects_encrypted_pdf_without_provider_call(gateway):
    client, calls, _, _ = gateway
    encrypted = io.BytesIO()
    writer = PdfWriter()
    writer.clone_document_from_reader(PdfReader(io.BytesIO(text_pdf("Fictional rule"))))
    writer.encrypt("fictional")
    writer.write(encrypted)
    response = client.post(
        "/v1/files", data={"purpose": "user_data"},
        files={"file": ("encrypted.pdf", encrypted.getvalue(), "application/pdf")},
    )
    assert response.status_code == 422
    assert calls == []


def test_qualified_facts_across_verified_pdf_pages(tmp_path):
    from evaluation.qualification.qualified_gateway import qualified_gateway
    from evaluation.synthetic_provider import fixture_provider

    writer = PdfWriter()
    for text in ("Currency: INR.", "Proposed payment: 6140."):
        writer.append(io.BytesIO(text_pdf(text)))
    buffer = io.BytesIO()
    writer.write(buffer)
    source = buffer.getvalue()
    with fixture_provider() as local, qualified_gateway(tmp_path, local) as (
        url, credential, _
    ), httpx.Client(base_url=url, trust_env=False) as api:
        token = credential("banking", "payment-summary", "owner", {"submit", "reveal"})
        auth = {"Authorization": "Bearer " + token}
        upload = api.post("/v1/files", data={"purpose": "user_data"}, headers=auth,
                          files={"file": ("internal-schedule.pdf", source, "application/pdf")})
        assert upload.status_code == 200, upload.json()
        assert b'{"currency":"INR","proposed_payment":6140}' in local.requests[-1]["body"]
        assert b"internal-schedule" not in local.requests[-1]["body"]
        file_id = upload.json()["id"]
        assert api.get(f"/v1/files/{file_id}/content", headers=auth).content == source
