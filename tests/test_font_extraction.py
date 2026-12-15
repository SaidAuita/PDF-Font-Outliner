"""Unit tests for embedded font extraction, unembedded font rejection, and Type 3 diagnostics."""

from __future__ import annotations

import pikepdf
import pytest

from app.core.font_extractor import (
    Type3UnsupportedError,
    UnembeddedFontError,
    extract_font,
)
from tests.sample_generator import ensure_sample_pdfs


def test_extract_truetype_2048_upm() -> None:
    p1, _, _ = ensure_sample_pdfs()
    with pikepdf.open(p1) as pdf:
        fdict = pdf.pages[0].Resources.Font["/F1"]
        ef = extract_font("/F1", fdict)
        assert ef.outline_format == "truetype"
        assert ef.units_per_em == 2048.0
        assert ef.font_matrix == pytest.approx((1.0 / 2048.0, 0.0, 0.0, 1.0 / 2048.0, 0.0, 0.0))
        assert "O" in ef.glyph_set


def test_extract_opentype_cff_and_cid() -> None:
    _, p2, _ = ensure_sample_pdfs()
    with pikepdf.open(p2) as pdf:
        f_cff = extract_font("/F1", pdf.pages[0].Resources.Font["/F1"])
        assert f_cff.outline_format == "opentype_cff"
        assert f_cff.units_per_em == 1000.0
        assert "O" in f_cff.glyph_set

        f_cid = extract_font("/C0", pdf.pages[0].Resources.Font["/C0"])
        assert f_cid.pdf_subtype == "/Type0"
        assert f_cid.descendant_subtype == "/CIDFontType2"
        assert f_cid.outline_format == "truetype"


def test_reject_unembedded_font_without_system_substitution() -> None:
    pdf = pikepdf.Pdf.new()
    unembedded = pikepdf.Dictionary(
        Type=pikepdf.Name("/Font"),
        Subtype=pikepdf.Name("/Type1"),
        BaseFont=pikepdf.Name("/Helvetica"),
    )
    with pytest.raises(UnembeddedFontError):
        extract_font("/F_UNEMBEDDED", unembedded)


def test_type3_pure_vector_extracted_and_raster_type3_rejected() -> None:
    pdf = pikepdf.Pdf.new()
    # 1. Monochrome pure-vector Type 3 font -> extracted as type3_vector
    g_a = pdf.make_stream(b"500 0 d0 50 0 m 250 700 l 450 0 l h f")
    t3_vec = pikepdf.Dictionary(
        Type=pikepdf.Name("/Font"),
        Subtype=pikepdf.Name("/Type3"),
        FontBBox=pikepdf.Array([0, 0, 500, 700]),
        FontMatrix=pikepdf.Array([0.001, 0, 0, 0.001, 0, 0]),
        CharProcs=pikepdf.Dictionary(A=g_a),
        Encoding=pikepdf.Dictionary(
            Type=pikepdf.Name("/Encoding"),
            Differences=pikepdf.Array([65, pikepdf.Name("/A")]),
        ),
    )
    ef = extract_font("/T3V", t3_vec)
    assert ef.outline_format == "type3_vector"
    assert "A" in ef.glyph_set

    # 2. Type 3 font containing raster/Do operator -> rejected with Type3UnsupportedError
    g_img = pdf.make_stream(b"500 0 d0 /Im0 Do")
    t3_ras = pikepdf.Dictionary(
        Type=pikepdf.Name("/Font"),
        Subtype=pikepdf.Name("/Type3"),
        FontBBox=pikepdf.Array([0, 0, 500, 700]),
        FontMatrix=pikepdf.Array([0.001, 0, 0, 0.001, 0, 0]),
        CharProcs=pikepdf.Dictionary(A=g_img),
        Encoding=pikepdf.Dictionary(
            Type=pikepdf.Name("/Encoding"),
            Differences=pikepdf.Array([65, pikepdf.Name("/A")]),
        ),
    )
    with pytest.raises(Type3UnsupportedError) as exc_info:
        extract_font("/T3R", t3_ras)
    diag = exc_info.value.diagnostic
    assert diag.glyph_count == 1
    assert diag.pure_vector_glyphs is False
    assert diag.contains_raster_images is True
