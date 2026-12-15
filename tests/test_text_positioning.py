"""Unit tests for 2D affine matrix math, text positioning operators, and exact quadratic-to-cubic elevation."""

from __future__ import annotations

import pikepdf
import pytest

from app.core.font_extractor import extract_font
from app.core.font_mapper import FontMapper
from app.core.glyph_outliner import ExactCubicOutlinePen, GlyphOutliner
from app.core.glyph_positioner import position_tj_array, position_tj_string
from app.core.graphics_state import TextStateParams, mat_mul, transform_point
from app.core.text_state import TextObjectState
from tests.sample_generator import GLYPH_SPECS, ensure_sample_pdfs


def test_exact_quadratic_to_cubic_degree_elevation() -> None:
    """Verify that quadratic Bézier (P0, Q1, P2) degree-elevates to an analytically identical cubic curve."""
    p0 = (10.0, 20.0)
    q1 = (55.0, 140.0)
    p2 = (120.0, 35.0)

    pen = ExactCubicOutlinePen(glyph_set=None)
    pen.moveTo(p0)
    pen.qCurveTo(q1, p2)
    pen.closePath()

    assert len(pen.commands) == 3
    assert pen.commands[1].op == "c"
    c1, c2, end = pen.commands[1].pts
    assert end == pytest.approx(p2)

    # Evaluate quadratic B_q(t) and cubic B_c(t) at multiple parameter values t in [0, 1]
    for t in (0.0, 0.17, 0.33, 0.5, 0.75, 1.0):
        u = 1.0 - t
        qx = u * u * p0[0] + 2 * u * t * q1[0] + t * t * p2[0]
        qy = u * u * p0[1] + 2 * u * t * q1[1] + t * t * p2[1]

        cx = (u**3) * p0[0] + 3 * (u**2) * t * c1[0] + 3 * u * (t**2) * c2[0] + (t**3) * end[0]
        cy = (u**3) * p0[1] + 3 * (u**2) * t * c1[1] + 3 * u * (t**2) * c2[1] + (t**3) * end[1]

        assert cx == pytest.approx(qx, abs=1e-11)
        assert cy == pytest.approx(qy, abs=1e-11)


def test_row_vector_matrix_concatenation_and_tj_positioning() -> None:
    translate = (1.0, 0.0, 0.0, 1.0, 10.0, 20.0)
    scale = (2.0, 0.0, 0.0, 3.0, 0.0, 0.0)
    combined = mat_mul(translate, scale)
    assert transform_point(0.0, 0.0, combined) == pytest.approx((20.0, 60.0))

    p1, _, _ = ensure_sample_pdfs()
    with pikepdf.open(p1) as pdf:
        ef = extract_font("/F1", pdf.pages[0].Resources.Font["/F1"])
        mapper = FontMapper(ef)
        outliner = GlyphOutliner()
        assert len(outliner.get_outline(ef, "O")) > 4

        tparams = TextStateParams(
            font_name="/F1",
            font_size=20.0,
            char_space=2.0,
            word_space=5.0,
            horiz_scaling=150.0,
        )
        tobj = TextObjectState()
        tobj.begin_text()
        tobj.set_text_matrix((1.0, 0.0, 0.0, 1.0, 100.0, 500.0))

        positioned = position_tj_string(b"A ", ef, mapper, tobj, tparams)
        assert len(positioned) == 2
        w_a = GLYPH_SPECS["A"][1] / 1000.0
        w_sp = GLYPH_SPECS["space"][1] / 1000.0
        th = 1.5
        expected_x_after_a = 100.0 + (w_a * 20.0 + 2.0) * th
        expected_x_after_sp = expected_x_after_a + (w_sp * 20.0 + 2.0 + 5.0) * th
        assert tobj.text_matrix[4] == pytest.approx(expected_x_after_sp)

        # Verify TJ numeric adjustment: positive value shifts left (-adj/1000 * Tfs * Th)
        position_tj_array([pikepdf.String("O"), 100], ef, mapper, tobj, tparams)
        w_o = GLYPH_SPECS["O"][1] / 1000.0
        expected_after_tj = expected_x_after_sp + (w_o * 20.0 + 2.0) * th - (0.1 * 20.0 * th)
        assert tobj.text_matrix[4] == pytest.approx(expected_after_tj)
