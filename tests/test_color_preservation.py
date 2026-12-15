"""Tests verifying prepress color spaces (CMYK, Separation Spot), Overprint, Boxes, and untouched Images."""

from __future__ import annotations

from pathlib import Path

import pikepdf

from app.core.pdf_analyzer import analyze_pdf
from app.core.pdf_rewriter import convert_pdf_to_outlines
from app.core.pdf_validator import validate_conversion
from tests.sample_generator import _make_simple_font_dict, ensure_sample_pdfs, ensure_test_fonts


def test_cmyk_spot_overprint_and_boxes_preserved(tmp_path: Path) -> None:
    _, _, p3 = ensure_sample_pdfs()
    out_p3 = tmp_path / "03_cmyk_outlined.pdf"

    before_info = analyze_pdf(p3)
    assert "DeviceCMYK" in before_info.color_spaces
    assert "Separation" in before_info.color_spaces
    assert "PANTONE_485_C" in before_info.spot_colors
    assert before_info.has_overprint is True
    assert before_info.pages[0].trim_box == [15.0, 15.0, 580.0, 405.0]
    assert before_info.pages[0].bleed_box == [5.0, 5.0, 590.0, 415.0]

    summary = convert_pdf_to_outlines(p3, out_p3)
    val = validate_conversion(p3, out_p3, rewrite_summary=summary)

    assert val.status == "SUCCESS"
    assert val.color_spaces_preserved is True
    assert val.spot_colors_preserved is True
    assert val.overprint_preserved is True
    assert val.page_geometry_preserved is True


def test_raster_image_xobject_bytes_never_reencoded(tmp_path: Path) -> None:
    ttf_path, _ = ensure_test_fonts()
    src = tmp_path / "with_image.pdf"
    dst = tmp_path / "with_image_outlined.pdf"

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(300.0, 200.0))
    f1 = _make_simple_font_dict(pdf, ttf_path.read_bytes(), is_cff_opentype=False, base_font="TestGeoSans")

    # Raw 2x2 CMYK image stream (16 bytes)
    raw_cmyk_pixels = bytes([255, 0, 0, 0, 0, 255, 0, 0, 0, 0, 255, 0, 0, 0, 0, 255])
    im = pdf.make_indirect(pdf.make_stream(raw_cmyk_pixels))
    im["/Type"] = pikepdf.Name("/XObject")
    im["/Subtype"] = pikepdf.Name("/Image")
    im["/Width"] = 2
    im["/Height"] = 2
    im["/ColorSpace"] = pikepdf.Name("/DeviceCMYK")
    im["/BitsPerComponent"] = 8

    page.Resources = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=f1),
        XObject=pikepdf.Dictionary(Im0=im),
    )
    page.Contents = pdf.make_stream(
        b"q 80 0 0 80 30 60 cm /Im0 Do Q BT /F1 28 Tf 1 0 0 1 130 95 Tm 0 0 0 1 k (CMYK IMG) Tj ET"
    )
    pdf.save(src)

    summary = convert_pdf_to_outlines(src, dst)
    val = validate_conversion(src, dst, rewrite_summary=summary)
    assert val.status == "SUCCESS"
    assert val.images_byte_identical is True
    assert val.no_unexpected_images is True
