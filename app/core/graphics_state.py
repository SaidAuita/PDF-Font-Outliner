"""2D affine matrix math and PDF Graphics State stack tracking (ISO 32000-1 §8.3–8.4)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

# PDF 6-element matrix [a, b, c, d, e, f] representing:
# [[a, b, 0],
#  [c, d, 0],
#  [e, f, 1]]
Matrix = tuple[float, float, float, float, float, float]

IDENTITY_MATRIX: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1: Matrix, m2: Matrix) -> Matrix:
    """Multiply two PDF 3x3 affine matrices (row-vector convention: v' = v * m1 * m2)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def transform_point(x: float, y: float, m: Matrix) -> tuple[float, float]:
    """Transform 2D point (x, y) using PDF row-vector affine matrix m."""
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


@dataclass
class TextStateParams:
    """Graphics-state text parameters that persist across BT/ET blocks (saveable via q/Q)."""

    char_space: float = 0.0      # Tc
    word_space: float = 0.0      # Tw
    horiz_scaling: float = 100.0 # Tz (percentage, 100 = 1.0)
    leading: float = 0.0         # TL
    font_name: str | None = None # Tf resource name (e.g. "/F1")
    font_size: float = 0.0       # Tf size
    render_mode: int = 0         # Tr (0..7)
    rise: float = 0.0            # Ts


@dataclass
class GraphicsState:
    """Current PDF graphics state (CTM, colors, line style, ExtGState, persistent text params)."""

    ctm: Matrix = IDENTITY_MATRIX
    stroke_color_space: str = "/DeviceGray"
    nonstroke_color_space: str = "/DeviceGray"
    stroke_color: tuple[float | str, ...] = (0.0,)
    nonstroke_color: tuple[float | str, ...] = (0.0,)
    line_width: float = 1.0
    line_cap: int = 0
    line_join: int = 0
    miter_limit: float = 10.0
    ext_gstate_names: list[str] = field(default_factory=list)
    text: TextStateParams = field(default_factory=TextStateParams)


class GraphicsStateStack:
    """Tracks PDF q/Q graphics state stack during content stream traversal."""

    def __init__(self) -> None:
        self.current: GraphicsState = GraphicsState()
        self._stack: list[GraphicsState] = []

    def push(self) -> None:
        """Handle `q` operator."""
        self._stack.append(deepcopy(self.current))

    def pop(self) -> None:
        """Handle `Q` operator."""
        if self._stack:
            self.current = self._stack.pop()

    def concat_ctm(self, m: Matrix) -> None:
        """Handle `cm` operator: CTM_new = M * CTM_old."""
        self.current.ctm = mat_mul(m, self.current.ctm)

    @property
    def depth(self) -> int:
        return len(self._stack)
