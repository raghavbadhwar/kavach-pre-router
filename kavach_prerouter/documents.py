"""Parse local documents and send only the protected text to the local provider."""

import base64
import binascii
import csv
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

from .errors import GatewayError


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


async def upload(request: Request, scope, vault, sender) -> dict:
    filename, suffix, content_type, purpose, raw = await _read_upload(request)
    text = await run_in_threadpool(_parse_document, suffix, raw)
    protected = await run_in_threadpool(vault.mask, scope, text)
    masked_bytes = protected.encode("utf-8")
    if len(masked_bytes) > MAX_MASKED_BYTES:
        raise GatewayError(413, "masked_document_too_large")
    response = await sender.request(
        scope, "POST", "/v1/files", data={"purpose": purpose},
        files={"file": ("document.txt", masked_bytes, "text/plain")},
    )
    try:
        upstream = response.json() if response.is_success else None
    except ValueError:
        upstream = None
    upstream_id = upstream.get("id") if isinstance(upstream, dict) else None
    if not isinstance(upstream_id, str) or not FILE_ID.fullmatch(upstream_id):
        raise GatewayError(502, "invalid_provider_file")

    metadata = {
        "object": "file", "filename": filename, "purpose": purpose, "bytes": len(raw),
        "created_at": int(time.time()), "status": "processed",
    }
    file_id = await run_in_threadpool(vault.put_file, scope, {
        "metadata": metadata, "upstream_id": upstream_id,
        "content_type": content_type, "original": base64.b64encode(raw).decode("ascii"),
    }, protected_text=protected)
    return {"id": file_id, **metadata}


def resolve_file(scope, file_id: str, vault) -> str:
    record = vault.get_file(scope, file_id, renew_tokens=True)
    upstream_id = record.get("upstream_id")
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
