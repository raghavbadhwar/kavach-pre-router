"""Parse local documents and send only the protected text to the local provider."""

import base64
import binascii
import csv
import hashlib
import io
import re
import subprocess
import sys
import time
from pathlib import PurePath
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import structural_packs
from .errors import GatewayError
from .policy import ReviewRequired, TASKS
from .review import Wire


MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 32 * 1024
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024
MAX_MASKED_BYTES = 4 * 1024 * 1024
MAX_PDF_PAGES = 50
PURPOSES = {"user_data", "assistants"}
FORMATS = {
    ".txt": ("text/plain",),
    ".md": ("text/markdown", "text/x-markdown", "text/plain"),
    ".csv": ("text/csv", "text/plain"),
    ".pdf": ("application/pdf",),
}
FILE_ID = re.compile(r"file-[A-Za-z0-9_-]{1,120}")
CACHE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class InMemoryMultipartParser(MultiPartParser):
    # A derivative is safe for upload only after masking. Keep original parts
    # in memory under the body cap so the parser does not spool raw files to disk.
    spool_max_size = MAX_REQUEST_BYTES
    complete = False

    def on_end(self) -> None:
        self.complete = True


async def _bounded_body(request: Request):
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_REQUEST_BYTES:
            raise GatewayError(413, "file_too_large")
        yield chunk


async def _read_upload(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise GatewayError(415, "multipart_required")
    if request.headers.get("content-encoding", "identity").strip().lower() != "identity":
        raise GatewayError(415, "unsupported_content_encoding")
    size = request.headers.get("content-length")
    if size is not None:
        if not re.fullmatch(r"[0-9]{1,12}", size):
            raise GatewayError(400, "invalid_multipart")
        if int(size) > MAX_REQUEST_BYTES:
            raise GatewayError(413, "file_too_large")
    parser = InMemoryMultipartParser(
        request.headers, _bounded_body(request), max_files=1, max_fields=1, max_part_size=64,
    )
    try:
        form = await parser.parse()
    except MultiPartException:
        raise GatewayError(400, "invalid_multipart") from None
    try:
        if not parser.complete:
            raise GatewayError(400, "invalid_multipart")
        file = form.get("file")
        purpose = form.get("purpose")
        if (
            set(form) != {"file", "purpose"}
            or not isinstance(file, UploadFile)
            or not isinstance(purpose, str)
            or purpose not in PURPOSES
        ):
            raise GatewayError(400, "invalid_file_form")
        if (
            file.headers.get("content-encoding", "identity").strip().lower() != "identity"
            or "content-transfer-encoding" in file.headers
        ):
            raise GatewayError(415, "unsupported_content_encoding")
        filename = file.filename
        if (
            not filename or len(filename.encode("utf-8")) > 255
            or any(ord(character) < 32 or ord(character) == 127 for character in filename)
            or "/" in filename or "\\" in filename
        ):
            raise GatewayError(400, "invalid_filename")
        suffix = PurePath(filename).suffix.lower()
        allowed_types = FORMATS.get(suffix)
        declared_type = (file.content_type or "").split(";", 1)[0].strip().lower()
        if not allowed_types or declared_type not in ("", "application/octet-stream", *allowed_types):
            raise GatewayError(415, "unsupported_file_format")
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise GatewayError(413, "file_too_large")
        return filename, suffix, allowed_types[0], purpose, raw
    finally:
        await form.close()


def _validate_text(text: str, *, pdf: bool = False) -> str:
    allowed_controls = "\t\r\n\f" if pdf else "\t\r\n"
    if not text.strip() or any(
        character not in allowed_controls and (ord(character) < 32 or 127 <= ord(character) <= 159)
        for character in text
    ):
        raise ValueError("Expected non-empty text")
    return text


def _parse_document(suffix: str, raw: bytes) -> str:
    try:
        if suffix == ".pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError("Missing PDF header")
            # A small compressed PDF can expand substantially. Bound the child
            # before loading the parser and kill it if processing stalls.
            parsed = subprocess.run(
                [sys.executable, "-m", "kavach_prerouter.documents"], input=raw,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=8,
            )
            return parsed.stdout.decode("utf-8")
        text = _validate_text(raw.decode("utf-8-sig"))
        if suffix == ".csv":
            for _ in csv.reader(io.StringIO(text, newline=""), strict=True):
                pass
        return text
    except (ValueError, csv.Error, OSError, subprocess.SubprocessError):
        raise GatewayError(422, "unreadable_document") from None


def _pdf_worker():
    import resource

    memory_limit, cpu_limit = 512 * 1024 * 1024, 4
    for kind, limit in ((resource.RLIMIT_AS, memory_limit), (resource.RLIMIT_CPU, cpu_limit)):
        _, hard = resource.getrlimit(kind)
        resource.setrlimit(kind, (limit if hard == resource.RLIM_INFINITY else min(limit, hard), hard))

    from pypdf import PdfReader

    raw = sys.stdin.buffer.read(MAX_UPLOAD_BYTES + 1)
    reader = PdfReader(io.BytesIO(raw), strict=True)
    if len(raw) > MAX_UPLOAD_BYTES or reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
        raise ValueError("Unsupported PDF")
    pages = []
    extracted_size = 0
    for page in reader.pages:
        text = _validate_text(page.extract_text(), pdf=True).encode("utf-8")
        extracted_size += len(text) + 3
        if extracted_size > MAX_EXTRACTED_BYTES:
            raise ValueError("Extracted text exceeds limit")
        pages.append(text)
    sys.stdout.buffer.write(b"\n\f\n".join(pages))


def _protect_document(suffix, text, vault, scope):
    required = set()
    if suffix == ".csv":
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        columns = [index for index, label in enumerate(next(rows, ())) if structural_packs.protected_field(label)]
        if columns:
            for row in rows:
                if len(row) <= columns[-1]:
                    raise GatewayError(422, "unverified_protected_value")
                for index in columns:
                    required.add(structural_packs.validated_value(row[index]))
    protected = vault.mask(scope, text, required_values=required)
    if required and structural_packs.exact_spans(protected, required):
        raise GatewayError(422, "unverified_protected_value")
    return protected


async def upload(request: Request, scope, vault, sender) -> dict:
    filename, suffix, content_type, purpose, raw = await _read_upload(request)
    text = await run_in_threadpool(_parse_document, suffix, raw)
    protected = await run_in_threadpool(_protect_document, suffix, text, vault, scope)
    masked_bytes = protected.encode("utf-8")
    if len(masked_bytes) > MAX_MASKED_BYTES:
        raise GatewayError(413, "masked_document_too_large")
    response = await sender.request(
        scope, "POST", "/v1/files", data={"purpose": purpose},
        files={"file": ("document.txt", masked_bytes, "text/plain")},
    )
    return await _store_upload(scope, vault, response, {
        "filename": filename, "content_type": content_type, "bytes": len(raw),
        "original": base64.b64encode(raw).decode("ascii"),
    }, purpose=purpose, protected=protected)


async def read_qualified_upload(request, offload):
    filename, suffix, content_type, purpose, raw = await _read_upload(request)
    text = await offload(_parse_document, suffix, raw)
    return {"path": "/v1/files", "purpose": purpose}, {
        "text": text, "filename": filename, "content_type": content_type, "bytes": len(raw),
        "original": base64.b64encode(raw).decode("ascii"),
    }


def qualification_input(source, domain):
    """Keep the original file for its owner and prepare evidence for the task policy."""
    text = source["text"]
    if source["content_type"] == "application/pdf":
        # The bounded PDF worker emits a form feed between verified text pages.
        return text.replace("\f", "\n")
    if source["content_type"] != "text/csv":
        return text
    if len(text) > 65536:
        raise ReviewRequired
    # A task operates on one record. Mixed rows or unidentified columns need
    # an explicit local selection before any fact from the table can be sent.
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    header, record = next(rows, []), next(rows, [])
    names = [key.strip() for key in header]
    available = {field for (kind, _), fields in TASKS.items() if kind == domain for field in fields}
    if (not names or set(names) - available or len(set(names)) != len(names)
            or len(record) != len(names) or next(rows, None) is not None):
        raise ReviewRequired
    result = []
    for name, cell in zip(names, record):
        value = cell.strip()
        if name == "currency":
            pattern = r"INR"
        elif name.endswith("_date"):
            pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
        elif name == "start_time":
            pattern = r"[0-9]{2}:[0-9]{2}"
        else:
            pattern = r"(?:0|[1-9][0-9]{0,11})"
        if not re.fullmatch(pattern, value):
            raise ReviewRequired
        result.append(f"{name}: {value}")
    return "\n".join(result)


def document_wire(operation, projection):
    purpose = operation["purpose"]
    if purpose not in PURPOSES:
        raise GatewayError(500, "invalid_stored_file")
    encoded = projection.encode("utf-8")
    if len(encoded) > MAX_MASKED_BYTES:
        raise GatewayError(413, "masked_document_too_large")
    boundary = "kavach-" + hashlib.sha256(encoded).hexdigest()[:48]
    # Use a stable boundary so the approval digest describes the actual bytes.
    if boundary.encode("ascii") in encoded:
        raise GatewayError(422, "invalid_projected_document")
    content = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\n'
        f'{purpose}\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; '
        'filename="document.txt"\r\nContent-Type: text/plain\r\n\r\n'
    ).encode("ascii") + encoded + f"\r\n--{boundary}--\r\n".encode("ascii")
    return Wire(f"multipart/form-data; boundary={boundary}", content, projection)


async def deliver_qualified_upload(scope, vault, sender, operation, source, wire, qualification):
    response = await sender.request(scope, "POST", "/v1/files",
                                    content=wire.content, content_type=wire.content_type)
    return await _store_upload(scope, vault, response, source, purpose=operation["purpose"],
                               protected=wire.protected_text, qualification=qualification)


async def _store_upload(scope, vault, response, source, *, purpose, protected, qualification=None):
    try:
        upstream = response.json() if response.is_success else None
    except ValueError:
        upstream = None
    finally:
        await response.aclose()
    upstream_id = upstream.get("id") if isinstance(upstream, dict) else None
    if not isinstance(upstream_id, str) or not FILE_ID.fullmatch(upstream_id):
        raise GatewayError(502, "invalid_provider_file")
    metadata = {
        "object": "file", "filename": source["filename"], "purpose": purpose, "bytes": source["bytes"],
        "created_at": int(time.time()), "status": "processed",
    }
    record = {
        "metadata": metadata, "upstream_id": upstream_id,
        "content_type": source["content_type"], "original": source["original"],
    }
    if qualification is not None:
        record["qualification"] = qualification
    file_id = await run_in_threadpool(vault.put_file, scope, record, protected_text=protected)
    if qualification is not None and "reveal" not in scope.capabilities:
        metadata = {**metadata, "filename": "document.txt"}
    return {"id": file_id, **metadata}


def resolve_file(scope, file_id: str, vault, *, qualification=None) -> str:
    if qualification is not None:
        upstream_id = vault.get_file_reference(scope, file_id, renew_tokens=True, qualification=qualification)
    else:
        upstream_id = vault.get_file(scope, file_id, renew_tokens=True).get("upstream_id")
    if not isinstance(upstream_id, str) or not FILE_ID.fullmatch(upstream_id):
        raise GatewayError(500, "invalid_stored_file")
    return upstream_id


async def retrieve(scope, file_id: str, *, content: bool, vault, sender) -> Response:
    # The encrypted source is local and available even if the provider is down.
    record = await run_in_threadpool(vault.get_file, scope, file_id)
    metadata = record["metadata"]
    if not content:
        return JSONResponse({"id": file_id, **metadata}, headers=CACHE_HEADERS)
    try:
        original = base64.b64decode(record["original"], validate=True)
    except (binascii.Error, ValueError):
        raise GatewayError(500, "invalid_stored_file") from None
    disposition = "attachment; filename*=UTF-8''" + quote(metadata["filename"], safe="")
    return Response(
        original, media_type=record["content_type"],
        headers={**CACHE_HEADERS, "Content-Disposition": disposition},
    )


if __name__ == "__main__":
    _pdf_worker()
