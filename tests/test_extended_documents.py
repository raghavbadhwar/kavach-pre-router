"""Exercise extended documents over a live, scope-authenticated HTTP route."""

import io
import os
import subprocess
from pathlib import Path

import httpx
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject

from evaluation.harness import gateway
from evaluation.qualification.extended_documents import _PRIVATE, docx_fixture, run, upload
from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.documents import DOCX_TYPE
from kavach_prerouter.security import Scope, issue_token


def test_structural_docx_masks_hidden_runs_and_auxiliary_parts(tmp_path):
    data = docx_fixture()
    with fixture_provider() as provider, gateway(tmp_path, provider) as (url, key, _), \
            httpx.Client(base_url=url, trust_env=False) as client:
        token = issue_token(key, Scope("fictional", "documents", "test"))
        headers = {"Authorization": "Bearer " + token}
        response = upload(client, headers, "fixture-private.docx", DOCX_TYPE, data)
        assert response.status_code == 200
        derivative, = provider.files.values()
        assert b"Proposed payment: INR 4140." in derivative
        assert derivative.count(b"<KAVACH_") == len(_PRIVATE)
        assert all(value.encode() not in derivative for value in _PRIVATE)
        downloaded = client.get("/v1/files/" + response.json()["id"] + "/content", headers=headers)
        assert downloaded.content == data


def test_qualified_docx_only_releases_facts_and_verifies_file_responses():
    report = run([("fixture-private.docx", DOCX_TYPE, docx_fixture(), 4140, _PRIVATE)])
    document, = report["documents"]
    assert document["provider_projection"] == {"currency": "INR", "proposed_payment": 4140}
    assert document["provider_requests"] == 3
    assert document["model_confirmed"] and document["buffered_local_correction"]
    assert report["external_provider_requests"] == 0


def _dictionary(**values):
    return DictionaryObject({NameObject("/" + key): value for key, value in values.items()})


def _name(name):
    return NameObject("/" + name)


def _stream(data, **properties):
    result = DecodedStreamObject()
    result.set_data(data)
    result.update(_dictionary(**properties))
    return result


def _encode_pdf(writer):
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _fonts():
    return _dictionary(F1=_dictionary(Type=_name("Font"), Subtype=_name("Type1"), BaseFont=_name("Helvetica")))


@pytest.fixture(scope="module")
def ocr_fixtures():
    tessdata = Path(os.getenv("KAVACH_TEST_OCR_TESSDATA", "/usr/share/tesseract-ocr/5/tessdata"))
    if not (tessdata / "eng.traineddata").is_file() or not all(
        Path(path).is_file() for path in ("/usr/bin/pdftoppm", "/usr/bin/tesseract")
    ):
        pytest.skip("Optional local Poppler/Tesseract English runtime unavailable")
    original = PdfWriter()
    page = original.add_blank_page(width=540, height=220)
    page[_name("Resources")] = _dictionary(Font=_fonts())
    page.replace_contents(_stream(
        b"BT /F1 23 Tf 25 156 Td (Proposed payment: INR 6130.) Tj "
        b"0 -42 Td (Private note: fictional review intake.) Tj ET"
    ))
    raster = subprocess.run(
        ["/usr/bin/pdftoppm", "-r", "144", "-gray", "-singlefile", "-"],
        input=_encode_pdf(original), capture_output=True, check=True, timeout=8,
    ).stdout
    format_name, dimensions, maximum, pixels = raster.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    assert format_name == b"P5" and maximum == b"255" and len(pixels) == width * height

    writer = PdfWriter()
    image = _stream(pixels, Type=_name("XObject"), Subtype=_name("Image"), Width=NumberObject(width),
                    Height=NumberObject(height), BitsPerComponent=NumberObject(8), ColorSpace=_name("DeviceGray"))
    page = writer.add_blank_page(width=540, height=220)
    page[_name("Resources")] = _dictionary(XObject=_dictionary(Im0=writer._add_object(image.flate_encode())),
                                          Font=_fonts())
    visible = b"q 540 0 0 220 0 0 cm /Im0 Do Q"
    page.replace_contents(_stream(visible))
    scan = _encode_pdf(writer)
    assert PdfReader(io.BytesIO(scan)).pages[0].extract_text() == ""
    page.replace_contents(_stream(visible + b"\nBT /F1 16 Tf 42 20 Td (Proposed payment: INR 9027.) Tj ET"))
    return tessdata, scan, _encode_pdf(writer)


def test_local_ocr_releases_only_exact_raster_facts(ocr_fixtures):
    tessdata, scan, _ = ocr_fixtures
    report = run([("fixture-private.pdf", "application/pdf", scan, 6130,
                   ("Private note", "fictional review intake"))], tessdata=tessdata)
    document, = report["documents"]
    assert document["provider_projection"] == {"currency": "INR", "proposed_payment": 6130}
    assert document["provider_requests"] == 3 and document["reversible_original"]


def _assert_qualified_document_holds(tmp_path, source, options):
    with fixture_provider() as local, qualified_gateway(
        tmp_path, local, extra_env=options,
    ) as (url, tokens, _), httpx.Client(base_url=url, trust_env=False) as client:
        token = tokens("banking", "payment-summary", "synthetic", {"submit", "reveal"})
        response = upload(client, {"Authorization": "Bearer " + token},
                          "conflicting-synthetic.pdf", "application/pdf", source)
        assert response.status_code in {202, 422}
        assert not local.requests


def test_qualified_hybrid_with_conflicting_payment_is_stopped_before_dispatch(tmp_path, ocr_fixtures):
    tessdata, _, hybrid = ocr_fixtures
    assert "9027" in PdfReader(io.BytesIO(hybrid)).pages[0].extract_text()
    _assert_qualified_document_holds(tmp_path, hybrid, {
        "KAVACH_OCR_TESSDATA_DIR": str(tessdata), "KAVACH_OCR_LANGUAGE": "eng",
    })


@pytest.mark.parametrize("mode", ["rendering_mode_3", "zero_alpha", "off_crop_origin"])
def test_qualified_invisible_text_is_stopped_even_without_ocr(tmp_path, mode):
    writer = PdfWriter()
    page = writer.add_blank_page(width=540, height=220)
    page[_name("Resources")] = _dictionary(
        Font=_fonts(), ExtGState=_dictionary(GS0=_dictionary(ca=FloatObject(0), CA=FloatObject(0))),
    )
    # Crop off a lower section that remains inside the PDF's MediaBox.
    page.cropbox.lower_left = (0, 90) if mode == "off_crop_origin" else (0, 0)
    operator = {"rendering_mode_3": b"3 Tr", "zero_alpha": b"/GS0 gs", "off_crop_origin": b""}[mode]
    page.replace_contents(_stream(b"BT /F1 16 Tf " + operator + b" 42 20 Td (Proposed payment: INR 9027.) Tj ET"))
    invisible = _encode_pdf(writer)
    assert "9027" in PdfReader(io.BytesIO(invisible)).pages[0].extract_text()
    _assert_qualified_document_holds(tmp_path, invisible, {"KAVACH_OCR_TESSDATA_DIR": ""})
