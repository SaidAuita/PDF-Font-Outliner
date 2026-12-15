"""Exact vector contour extraction from fontTools GlyphSets with lossless quadratic-to-cubic elevation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fontTools.pens.basePen import BasePen

from app.core.font_extractor import ExtractedFont

Point2D = tuple[float, float]
PathOpType = Literal["m", "l", "c", "h"]


@dataclass(frozen=True)
class DesignPathCmd:
    """Single cubic path command in font design coordinates."""

    op: PathOpType
    pts: tuple[Point2D, ...]


class ExactCubicOutlinePen(BasePen):
    """FontTools BasePen converting glyph contours (including TrueType quadratics & composites) to exact cubics.

    Mathematical basis for quadratic (P0, Q1, P2) -> cubic (P0, C1, C2, P2) degree elevation:
      C1 = (P0 + 2 * Q1) / 3
      C2 = (P2 + 2 * Q1) / 3
    Zero geometric approximation error.
    """

    def __init__(self, glyph_set) -> None:
        super().__init__(glyphSet=glyph_set)
        self.commands: list[DesignPathCmd] = []

    def _moveTo(self, pt: Point2D) -> None:
        self.commands.append(DesignPathCmd("m", ((float(pt[0]), float(pt[1])),)))

    def _lineTo(self, pt: Point2D) -> None:
        self.commands.append(DesignPathCmd("l", ((float(pt[0]), float(pt[1])),)))

    def _curveToOne(self, pt1: Point2D, pt2: Point2D, pt3: Point2D) -> None:
        self.commands.append(
            DesignPathCmd(
                "c",
                (
                    (float(pt1[0]), float(pt1[1])),
                    (float(pt2[0]), float(pt2[1])),
                    (float(pt3[0]), float(pt3[1])),
                ),
            )
        )

    def _qCurveToOne(self, pt1: Point2D, pt2: Point2D) -> None:
        p0 = self._getCurrentPoint()
        x0, y0 = float(p0[0]), float(p0[1])
        qx, qy = float(pt1[0]), float(pt1[1])
        x2, y2 = float(pt2[0]), float(pt2[1])

        c1 = ((x0 + 2.0 * qx) / 3.0, (y0 + 2.0 * qy) / 3.0)
        c2 = ((x2 + 2.0 * qx) / 3.0, (y2 + 2.0 * qy) / 3.0)
        self._curveToOne(c1, c2, (x2, y2))

    def _closePath(self) -> None:
        self.commands.append(DesignPathCmd("h", ()))

    def _endPath(self) -> None:
        self.commands.append(DesignPathCmd("h", ()))


class GlyphOutliner:
    """Extracts and caches design-space cubic Bézier contours for glyphs."""

    def __init__(self) -> None:
        self._cache: dict[tuple[int, str], tuple[DesignPathCmd, ...]] = {}

    def get_outline(self, font: ExtractedFont, glyph_name: str) -> tuple[DesignPathCmd, ...]:
        """Return design-space cubic outline commands for `glyph_name` (empty tuple for whitespace)."""
        key = (id(font), glyph_name)
        if key in self._cache:
            return self._cache[key]

        glyph = font.glyph_set[glyph_name]
        pen = ExactCubicOutlinePen(font.glyph_set)
        glyph.draw(pen)

        # Filter degenerate contour consisting solely of 'm' + 'h' without segments
        cmds = _strip_empty_subpaths(pen.commands)
        result = tuple(cmds)
        self._cache[key] = result
        return result


def _strip_empty_subpaths(commands: list[DesignPathCmd]) -> list[DesignPathCmd]:
    """Remove degenerate move-only subpaths (`m` immediately followed by `h` or another `m`)."""
    cleaned: list[DesignPathCmd] = []
    subpath: list[DesignPathCmd] = []
    has_segment = False

    for cmd in commands:
        if cmd.op == "m":
            if subpath and has_segment:
                cleaned.extend(subpath)
            subpath = [cmd]
            has_segment = False
        elif cmd.op in {"l", "c"}:
            subpath.append(cmd)
            has_segment = True
        elif cmd.op == "h":
            if subpath and has_segment:
                subpath.append(cmd)
                cleaned.extend(subpath)
            subpath = []
            has_segment = False

    if subpath and has_segment:
        cleaned.extend(subpath)
    return cleaned
