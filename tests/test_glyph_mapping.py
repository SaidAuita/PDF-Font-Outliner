"""Unit tests for character code mapping, PDF encodings, CID CMaps, and single-byte space rules."""

from __future__ import annotations

import pikepdf
import pytest

from app.core.font_extractor import extract_font
from app.core.font_mapper import FontMapper, GlyphMappingError, ParsedCMap
from tests.sample_generator import GLYPH_SPECS, ensure_sample_pdfs


def test_simple_truetype_winansi_and_space_flag() -> None:
    p1, _, _ = ensure_sample_pdfs()
    with pikepdf.open(p1) as pdf:
        ef = extract_font("/F1", pdf.pages[0].Resources.Font["/F1"])
        mapper = FontMapper(ef)
        glyphs = mapper.decode_string(b"A O")
        assert [g.glyph_name for g in glyphs] == ["A", "space", "O"]
        assert glyphs[0].is_single_byte_space is False
        assert glyphs[1].is_single_byte_space is True
        assert glyphs[0].w0_em == pytest.approx(GLYPH_SPECS["A"][1] / 1000.0)


def test_cid_identity_h_two_byte_space_does_not_trigger_word_space() -> None:
    """ISO 32000-1 §9.3.3: 2-byte code 0x0020 in Identity-H must NOT set is_single_byte_space."""
    _, p2, _ = ensure_sample_pdfs()
    with pikepdf.open(p2) as pdf:
        ef = extract_font("/C0", pdf.pages[0].Resources.Font["/C0"])
        mapper = FontMapper(ef)
        # GID 0x0020 = 32 (valid GID in our 40-glyph TestGeoSans font)
        glyphs = mapper.decode_string(b"\x00\x20")
        assert len(glyphs) == 1
        assert glyphs[0].is_single_byte_space is False


def test_custom_embedded_cmap_stream_parsing() -> None:
    pdf = pikepdf.Pdf.new()
    cmap_bytes = (
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"/WMode 0 def\n"
        b"1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        b"2 begincidchar\n<20> 1\n<41> 5\nendcidchar\n"
        b"1 begincidrange\n<30> <32> 10\nendcidrange\n"
        b"1 beginbfrange\n<42> <44> [<0020> <0025> <0029>]\nendbfrange\n"
        b"endcmap CMapName currentdict /CMap defineresource pop end end"
    )
    st = pdf.make_stream(cmap_bytes)
    cmap = ParsedCMap.from_stream(st)
    decoded = cmap.decode_bytes(b" A02BD")
    assert decoded == [(b" ", 1), (b"A", 5), (b"0", 10), (b"2", 12), (b"B", 0x20), (b"D", 0x29)]


def test_unmapped_code_raises_explicit_error() -> None:
    p1, _, _ = ensure_sample_pdfs()
    with pikepdf.open(p1) as pdf:
        ef = extract_font("/F1", pdf.pages[0].Resources.Font["/F1"])
        mapper = FontMapper(ef)
        # Lowercase 'z' (0x7A) was intentionally not included in TestGeoSans
        with pytest.raises(GlyphMappingError):
            mapper.decode_string(b"z")
