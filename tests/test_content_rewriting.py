"""Unit tests for all 8 Tr modes, clipping path emission, inline colors, and nested Form XObjects."""

from __future__ import annotations

from pathlib import Path

import pikepdf
import pypdfium2 as pdfium

from app.core.pdf_rewriter import RewriteOptions, convert_pdf_to_outlines
from app.core.pdf_validator import validate_conversion
from app.diagnostics.font_report import inspect_residual_fonts
from tests.sample_generator import _make_simple_font_dict, ensure_sample_pdfs, ensure_test_fonts


def test_all_eight_text_rendering_modes_tr_0_to_7(tmp_path: Path) -> None:
    ttf_path, _ = ensure_test_fonts()
    ttf_bytes = ttf_path.read_bytes()

    src = tmp_path / "tr_modes.pdf"
    dst = tmp_path / "tr_modes_outlined.pdf"

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(400.0, 500.0))
    f1 = _make_simple_font_dict(pdf, ttf_bytes, is_cff_opentype=False, base_font="TestGeoSans")
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f1))

    lines: list[bytes] = [b"0.8 w 0.1 0.2 0.3 RG 0.2 0.4 0.7 rg"]
    for tr in range(8):
        y = 440 - tr * 50
        lines.append(
            f"q BT /F1 24 Tf 1 0 0 1 30 {y} Tm {tr} Tr (OAT 123) Tj ET "
            f"0.9 0.2 0.1 rg 25 {y - 5} 250 30 re f Q".encode("ascii")
        )
    page.Contents = pdf.make_stream(b"\n".join(lines))
    pdf.save(src)

    summary = convert_pdf_to_outlines(src, dst)
    assert summary.text_objects_found == 8
    assert summary.text_objects_converted == 8
    assert summary.unsupported_objects == 0

    with pikepdf.open(dst) as out_pdf:
        res_fonts = inspect_residual_fonts(out_pdf)
        assert res_fonts.is_completely_outlined is True
        ops = [str(op) for _, op in pikepdf.parse_content_stream(out_pdf.pages[0])]
        # Tr 4..7 must emit real PDF clipping operators 'W' and 'n'!
        assert ops.count("W") == 4
        assert "S" in ops
        assert "B" in ops

    doc = pdfium.PdfDocument(str(dst))
    try:
        page0 = doc[0]
        tp = page0.get_textpage()
        assert tp.get_text_range().strip() == ""
        tp.close()
        page0.close()
    finally:
        doc.close()


def test_cyclic_form_xobject_protection(tmp_path: Path) -> None:
    ttf_path, _ = ensure_test_fonts()
    src = tmp_path / "cycle.pdf"
    dst = tmp_path / "cycle_outlined.pdf"

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(200.0, 200.0))
    f1 = _make_simple_font_dict(pdf, ttf_path.read_bytes(), is_cff_opentype=False, base_font="TestGeoSans")
    fm = pdf.make_indirect(pdf.make_stream(b"BT /F1 18 Tf 1 0 0 1 10 10 Tm (OAT) Tj ET"))
    fm["/Type"] = pikepdf.Name("/XObject")
    fm["/Subtype"] = pikepdf.Name("/Form")
    fm["/BBox"] = pikepdf.Array([0, 0, 100, 50])
    # Deliberate self-reference in Form XObject /Resources/XObject
    fm["/Resources"] = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=f1),
        XObject=pikepdf.Dictionary(SelfFm=fm),
    )
    page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=fm))
    page.Contents = pdf.make_stream(b"/Fm0 Do")
    pdf.save(src)

    summary = convert_pdf_to_outlines(src, dst)
    assert summary.text_objects_converted == 1


def test_type3_vector_font_end_to_end_outlining(tmp_path: Path) -> None:
    """Verify monochrome pure-vector Type 3 font converts cleanly to paths and passes visual validation."""
    src = tmp_path / "type3_vec.pdf"
    dst = tmp_path / "type3_vec_outlined.pdf"

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(250.0, 150.0))
    g_a = pdf.make_stream(b"600 0 d0 50 0 m 300 700 l 550 0 l 430 0 l 300 420 l 170 0 l h f")
    g_b = pdf.make_stream(b"550 0 d0 60 0 420 680 re f")
    t3 = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/Font"),
            Subtype=pikepdf.Name("/Type3"),
            FontBBox=pikepdf.Array([0, 0, 600, 700]),
            FontMatrix=pikepdf.Array([0.001, 0, 0, 0.001, 0, 0]),
            FirstChar=65,
            LastChar=66,
            Widths=pikepdf.Array([600, 550]),
            CharProcs=pikepdf.Dictionary(A=g_a, B=g_b),
            Encoding=pikepdf.Dictionary(
                Type=pikepdf.Name("/Encoding"),
                Differences=pikepdf.Array([65, pikepdf.Name("/A"), pikepdf.Name("/B")]),
            ),
        )
    )
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(T3=t3))
    page.Contents = pdf.make_stream(b"BT /T3 40 Tf 1 0 0 1 30 50 Tm 0.1 0.2 0.6 rg (ABA) Tj ET")
    pdf.save(src)

    summary = convert_pdf_to_outlines(src, dst, options=RewriteOptions(remove_unused_resources=True))
    val = validate_conversion(src, dst, rewrite_summary=summary, visual_dpi=200)
    assert val.status == "SUCCESS"
    assert val.fonts_remaining == 0
    assert val.pdfium_extracted_chars_after == 0
    with pikepdf.open(dst) as out_pdf:
        assert "/Font" not in out_pdf.pages[0].Resources


def test_prune_unused_font_resources_option(tmp_path: Path) -> None:
    p1, _, _ = ensure_sample_pdfs()
    dst_keep = tmp_path / "keep_res.pdf"
    dst_prune = tmp_path / "prune_res.pdf"

    convert_pdf_to_outlines(p1, dst_keep, options=RewriteOptions(remove_unused_resources=False))
    convert_pdf_to_outlines(p1, dst_prune, options=RewriteOptions(remove_unused_resources=True))

    with pikepdf.open(dst_keep) as pdf_k:
        assert "/Font" in pdf_k.pages[0].Resources
    with pikepdf.open(dst_prune) as pdf_p:
        assert "/Font" not in pdf_p.pages[0].Resources
