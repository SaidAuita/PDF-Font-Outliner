"""Positioning of individual glyphs and TJ kerning arrays in Horizontal & Vertical writing modes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pikepdf

from app.core.font_extractor import ExtractedFont
from app.core.font_mapper import FontMapper, MappedGlyph
from app.core.graphics_state import Matrix, TextStateParams, mat_mul
from app.core.text_state import TextObjectState


@dataclass(frozen=True)
class PositionedGlyph:
    """A resolved glyph paired with its exact Design-to-User-Space transformation matrix."""

    glyph_name: str
    user_matrix: Matrix


def position_tj_string(
    raw_bytes: bytes,
    font: ExtractedFont,
    mapper: FontMapper,
    text_obj: TextObjectState,
    text_params: TextStateParams,
) -> list[PositionedGlyph]:
    """Decode and position a single `Tj` byte string, updating `text_obj.text_matrix` in place."""
    positioned: list[PositionedGlyph] = []
    mapped_glyphs = mapper.decode_string(raw_bytes)
    for mg in mapped_glyphs:
        user_mat = _compute_glyph_user_matrix(mg, font, mapper.writing_mode, text_obj, text_params)
        positioned.append(PositionedGlyph(glyph_name=mg.glyph_name, user_matrix=user_mat))
        _advance_after_glyph(mg, mapper.writing_mode, text_obj, text_params)
    return positioned


def position_tj_array(
    tj_array: Iterable[object],
    font: ExtractedFont,
    mapper: FontMapper,
    text_obj: TextObjectState,
    text_params: TextStateParams,
) -> list[PositionedGlyph]:
    """Decode and position a `TJ` array of strings and numeric adjustments (ISO 32000-1 §9.4.3)."""
    positioned: list[PositionedGlyph] = []
    for item in tj_array:
        if isinstance(item, pikepdf.String):
            positioned.extend(
                position_tj_string(bytes(item), font, mapper, text_obj, text_params)
            )
        elif isinstance(item, (bytes, bytearray)):
            positioned.extend(
                position_tj_string(bytes(item), font, mapper, text_obj, text_params)
            )
        else:
            adj = float(item)  # type: ignore[arg-type]
            if adj != 0.0:
                _apply_tj_adjustment(adj, mapper.writing_mode, text_obj, text_params)
    return positioned


def _compute_glyph_user_matrix(
    mg: MappedGlyph,
    font: ExtractedFont,
    writing_mode: int,
    text_obj: TextObjectState,
    text_params: TextStateParams,
) -> Matrix:
    if writing_mode == 1:
        # Displace 1-em origin by (-vx, -vy) per ISO 32000-1 §9.7.4.3 before text state scaling
        v_shift: Matrix = (1.0, 0.0, 0.0, 1.0, -mg.vx_em, -mg.vy_em)
        effective_fm = mat_mul(font.font_matrix, v_shift)
        return text_obj.glyph_to_user_matrix(effective_fm, text_params)
    return text_obj.glyph_to_user_matrix(font.font_matrix, text_params)


def _advance_after_glyph(
    mg: MappedGlyph,
    writing_mode: int,
    text_obj: TextObjectState,
    text_params: TextStateParams,
) -> None:
    if writing_mode == 1:
        text_obj.advance_vertical(mg.w1_em, text_params, mg.is_single_byte_space)
    else:
        text_obj.advance_horizontal(mg.w0_em, text_params, mg.is_single_byte_space)


def _apply_tj_adjustment(
    adj: float,
    writing_mode: int,
    text_obj: TextObjectState,
    text_params: TextStateParams,
) -> None:
    if writing_mode == 1:
        ty = (-adj / 1000.0) * text_params.font_size
        text_obj.text_matrix = mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, ty), text_obj.text_matrix)
    else:
        th = text_params.horiz_scaling / 100.0
        tx = (-adj / 1000.0) * text_params.font_size * th
        text_obj.text_matrix = mat_mul((1.0, 0.0, 0.0, 1.0, tx, 0.0), text_obj.text_matrix)
