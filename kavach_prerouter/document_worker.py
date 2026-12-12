"""Bounded PDF and DOCX worker with no gateway or detector imports."""

import io
import os
import re
import sys
from pathlib import Path


MAX_PROMPT_BYTES = 64 * 1024
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024
MAX_PDF_PAGES = 50
_WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ASCII_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]")
_ASCII_PDF_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")
_WORD_PART = re.compile(r"word/(?:document|header[0-9]+|footer[0-9]+|footnotes|endnotes|comments)\.xml")


def validate_text(text: str, *, pdf: bool = False) -> str:
    if text.isascii():
        controls = _ASCII_PDF_CONTROLS if pdf else _ASCII_CONTROLS
        if not text.strip() or controls.search(text):
            raise ValueError("Expected non-empty text")
        return text
    allowed_controls = "\t\r\n\f" if pdf else "\t\r\n"
    if not text.strip() or any(
        character not in allowed_controls and (ord(character) < 32 or 127 <= ord(character) <= 159)
        for character in text
    ):
        raise ValueError("Expected non-empty text")
    return text


def _parse_docx(raw: bytes) -> str:
    from xml.etree import ElementTree
    from zipfile import ZipFile

    with ZipFile(io.BytesIO(raw)) as archive:
        parts = archive.infolist()
        names = {part.filename for part in parts}
        if (len(parts) > 256 or len(names) != len(parts) or "word/document.xml" not in names
                or sum(part.file_size for part in parts) > MAX_EXTRACTED_BYTES
                or any(name.startswith(("word/media/", "word/embeddings/", "word/activeX/"))
                       or name.endswith("vbaProject.bin") for name in names)):
            raise ValueError("Unsupported DOCX")
        paragraphs = []
        for name in ["word/document.xml", *sorted(name for name in names if name != "word/document.xml" and _WORD_PART.fullmatch(name))]:
            xml = archive.read(name).decode("utf-8-sig")
            if "\x00" in xml or "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
                raise ValueError("Unsupported DOCX XML")
            root = ElementTree.fromstring(xml)
            for node in root.iter(_WORD_NAMESPACE + "p"):
                text = "".join(part.text or "" if part.tag == _WORD_NAMESPACE + "t" else "\t"
                               for part in node.iter() if part.tag in (_WORD_NAMESPACE + "t", _WORD_NAMESPACE + "tab"))
                if text.strip():
                    paragraphs.append(text)
        return validate_text("\n".join(paragraphs))


def _ocr_page(raw: bytes, page: int, tessdata: str) -> str:
    import subprocess

    root = Path(tessdata)
    language = os.getenv("KAVACH_OCR_LANGUAGE", "eng")
    if (not root.is_absolute() or not root.is_dir() or not re.fullmatch(r"[a-z]{3}(?:\+[a-z]{3}){0,2}", language)
            or not all((root / (code + ".traineddata")).is_file() for code in language.split("+"))):
        raise ValueError("Invalid local OCR runtime")
    start = str(page)
    image = subprocess.run(["/usr/bin/pdftoppm", "-f", start, "-l", start, "-scale-to", "1800", "-png", "-singlefile", "-"],
                           input=raw, capture_output=True, check=True, timeout=4).stdout
    text = subprocess.run(["/usr/bin/tesseract", "stdin", "stdout", "--tessdata-dir", tessdata, "-l", language, "--psm", "3"],
                          input=image, capture_output=True, check=True, timeout=6,
                          env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
    return text.decode("utf-8")


def main():
    import resource

    memory_limit, cpu_limit = 512 * 1024 * 1024, 4
    for kind, limit in ((resource.RLIMIT_AS, memory_limit), (resource.RLIMIT_CPU, cpu_limit)):
        _, hard = resource.getrlimit(kind)
        resource.setrlimit(kind, (limit if hard == resource.RLIM_INFINITY else min(limit, hard), hard))

    raw = sys.stdin.buffer.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Document size exceeds limit")
    if sys.argv[1:] == ["--docx"]:
        result = _parse_docx(raw).encode("utf-8")
        if len(result) > MAX_EXTRACTED_BYTES:
            raise ValueError("Extracted text exceeds limit")
        sys.stdout.buffer.write(result)
        return

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
        raise ValueError("Unsupported PDF")
    pages = []
    extracted_size = 0
    tessdata = os.getenv("KAVACH_OCR_TESSDATA_DIR") if "--ocr" in sys.argv[1:] else None
    qualified = "--qualified" in sys.argv[1:]
    for number, page in enumerate(reader.pages, 1):
        hidden = raster = False
        resources = page.get("/Resources")
        graphics = resources.get_object().get("/ExtGState") if resources is not None else None

        def observe(operand, arguments, _cm, _tm):
            nonlocal hidden, raster
            if operand == b"Tr" and arguments and int(arguments[0]) in (3, 7):
                hidden = True
            if operand == b"gs" and arguments and graphics is not None:
                options = graphics.get_object().get(arguments[0])
                if options is not None and any(options.get_object().get(name) == 0 for name in ("/ca", "/CA")):
                    hidden = True
            if operand in (b"Do", b"INLINE IMAGE"):
                raster = True

        def check_visibility(text, transform, matrix, _font, _size):
            nonlocal hidden
            if not text.strip():
                return
            x = transform[0] * matrix[4] + transform[2] * matrix[5] + transform[4]
            y = transform[1] * matrix[4] + transform[3] * matrix[5] + transform[5]
            bounds = page.cropbox
            if not (bounds.left <= x <= bounds.right and bounds.bottom <= y <= bounds.top):
                hidden = True

        extracted = page.extract_text(visitor_operand_before=observe if qualified else None,
                                      visitor_text=check_visibility if qualified else None)
        if qualified and (hidden or tessdata and raster and extracted.strip()):
            raise ValueError("Ambiguous document text layer")
        if not extracted.strip() and tessdata and number <= 10:
            extracted = _ocr_page(raw, number, tessdata)
        text = validate_text(extracted, pdf=True).encode("utf-8")
        extracted_size += len(text) + 3
        if extracted_size > MAX_EXTRACTED_BYTES:
            raise ValueError("Extracted text exceeds limit")
        pages.append(text)
    sys.stdout.buffer.write(b"\n\f\n".join(pages))


if __name__ == "__main__":
    main()
