"""PDF Text Object State (`BT`..`ET`) and Text Matrix calculations (ISO 32000-1 §9.4)."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.graphics_state import IDENTITY_MATRIX, Matrix, TextStateParams, mat_mul


@dataclass
class TextObjectState:
    """Per-BT..ET transient text matrices (`Tm` and `Tlm`)."""

    text_matrix: Matrix = IDENTITY_MATRIX
    line_matrix: Matrix = IDENTITY_MATRIX
    in_text_object: bool = False

    def begin_text(self) -> None:
        """Handle `BT`: reset Tm and Tlm to identity."""
        self.text_matrix = IDENTITY_MATRIX
        self.line_matrix = IDENTITY_MATRIX
        self.in_text_object = True

    def end_text(self) -> None:
        """Handle `ET`."""
        self.in_text_object = False

    def set_text_matrix(self, m: Matrix) -> None:
        """Handle `a b c d e f Tm`: sets both Tm and Tlm."""
        self.text_matrix = m
        self.line_matrix = m

    def move_text(self, tx: float, ty: float) -> None:
        """Handle `tx ty Td`: Tlm = [1 0 0 1 tx ty] * Tlm; Tm = Tlm."""
        translate: Matrix = (1.0, 0.0, 0.0, 1.0, tx, ty)
        self.line_matrix = mat_mul(translate, self.line_matrix)
        self.text_matrix = self.line_matrix

    def move_text_set_leading(self, tx: float, ty: float, params: TextStateParams) -> None:
        """Handle `tx ty TD`: sets TL = -ty, then executes `tx ty Td`."""
        params.leading = -ty
        self.move_text(tx, ty)

    def next_line(self, params: TextStateParams) -> None:
        """Handle `T*`: equivalent to `0 -TL Td`."""
        self.move_text(0.0, -params.leading)

    def glyph_to_user_matrix(self, font_matrix: Matrix, params: TextStateParams) -> Matrix:
        """Compute matrix mapping font design units directly to Current User Space.

        T_user = FontMatrix * [[Tfs * Th, 0, 0], [0, Tfs, 0], [0, Trise, 1]] * Tm
        """
        th = params.horiz_scaling / 100.0
        tfs = params.font_size
        state_mat: Matrix = (tfs * th, 0.0, 0.0, tfs, 0.0, params.rise)
        return mat_mul(font_matrix, mat_mul(state_mat, self.text_matrix))

    def advance_horizontal(self, w0_em: float, params: TextStateParams, is_space: bool, tj_adj: float = 0.0) -> None:
        """Advance Tm horizontally according to ISO 32000-1 §9.4.4:

        tx = ((w0 - TJ/1000) * Tfs + Tc + Tw_if_space) * Th
        Tm = [1 0 0 1 tx 0] * Tm
        """
        th = params.horiz_scaling / 100.0
        tw = params.word_space if is_space else 0.0
        tx = ((w0_em - tj_adj / 1000.0) * params.font_size + params.char_space + tw) * th
        self.text_matrix = mat_mul((1.0, 0.0, 0.0, 1.0, tx, 0.0), self.text_matrix)

    def advance_vertical(self, w1_em: float, params: TextStateParams, is_space: bool, tj_adj: float = 0.0) -> None:
        """Advance Tm vertically (Writing Mode 1) according to ISO 32000-1 §9.4.4:

        ty = (w1 - TJ/1000) * Tfs + Tc + Tw_if_space
        Tm = [1 0 0 1 0 ty] * Tm
        """
        tw = params.word_space if is_space else 0.0
        ty = (w1_em - tj_adj / 1000.0) * params.font_size + params.char_space + tw
        self.text_matrix = mat_mul((1.0, 0.0, 0.0, 1.0, 0.0, ty), self.text_matrix)
