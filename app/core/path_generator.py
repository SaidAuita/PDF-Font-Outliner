"""PDF Path Operator generation (`m`, `l`, `c`, `h`, `f`, `S`, `B`, `W`, `n`) for all 8 Tr modes."""

from __future__ import annotations

import pikepdf

from app.core.font_extractor import ExtractedFont
from app.core.glyph_outliner import DesignPathCmd, GlyphOutliner
from app.core.glyph_positioner import PositionedGlyph
from app.core.graphics_state import Matrix, transform_point

OP_Q_PUSH = pikepdf.Operator("q")
OP_Q_POP = pikepdf.Operator("Q")
OP_MOVE = pikepdf.Operator("m")
OP_LINE = pikepdf.Operator("l")
OP_CURVE = pikepdf.Operator("c")
OP_CLOSE = pikepdf.Operator("h")
OP_FILL = pikepdf.Operator("f")       # Nonzero winding fill (standard for TrueType & Type1/CFF glyphs)
OP_STROKE = pikepdf.Operator("S")     # Stroke path
OP_FILL_STROKE = pikepdf.Operator("B")  # Nonzero winding fill + stroke
OP_CLIP = pikepdf.Operator("W")       # Nonzero winding clip
OP_ENDPATH = pikepdf.Operator("n")    # End path without filling or stroking


def _clean_coord(val: float) -> float:
    """Round coordinate to 5 decimal places (~0.0035 um) and eliminate -0.0."""
    r = round(val, 5)
    return 0.0 if abs(r) < 1e-7 else r


def build_transformed_path_instructions(
    commands: tuple[DesignPathCmd, ...],
    user_matrix: Matrix,
) -> list[pikepdf.ContentStreamInstruction]:
    """Transform design-space cubic outline commands into User Space PDF path instructions."""
    insts: list[pikepdf.ContentStreamInstruction] = []
    for cmd in commands:
        if cmd.op == "m":
            x, y = transform_point(cmd.pts[0][0], cmd.pts[0][1], user_matrix)
            insts.append(pikepdf.ContentStreamInstruction([_clean_coord(x), _clean_coord(y)], OP_MOVE))
        elif cmd.op == "l":
            x, y = transform_point(cmd.pts[0][0], cmd.pts[0][1], user_matrix)
            insts.append(pikepdf.ContentStreamInstruction([_clean_coord(x), _clean_coord(y)], OP_LINE))
        elif cmd.op == "c":
            x1, y1 = transform_point(cmd.pts[0][0], cmd.pts[0][1], user_matrix)
            x2, y2 = transform_point(cmd.pts[1][0], cmd.pts[1][1], user_matrix)
            x3, y3 = transform_point(cmd.pts[2][0], cmd.pts[2][1], user_matrix)
            insts.append(
                pikepdf.ContentStreamInstruction(
                    [
                        _clean_coord(x1),
                        _clean_coord(y1),
                        _clean_coord(x2),
                        _clean_coord(y2),
                        _clean_coord(x3),
                        _clean_coord(y3),
                    ],
                    OP_CURVE,
                )
            )
        elif cmd.op == "h":
            insts.append(pikepdf.ContentStreamInstruction([], OP_CLOSE))
    return insts


def generate_text_run_instructions(
    positioned_glyphs: list[PositionedGlyph],
    font: ExtractedFont,
    outliner: GlyphOutliner,
    render_mode: int,
    accumulated_clip_paths: list[pikepdf.ContentStreamInstruction],
) -> list[pikepdf.ContentStreamInstruction]:
    """Generate PDF painting instructions for a text-showing run across all 8 Tr modes (ISO 32000-1 §9.3.6).

    Text Rendering Modes:
      0: Fill (`q <paths> f Q`)
      1: Stroke (`q <paths> S Q`)
      2: Fill, then stroke (`q <paths> B Q`)
      3: Invisible (neither fill nor stroke; preserves invisible vector anchor `q x y m n Q` with zero font usage)
      4: Fill and add to path for clipping at ET
      5: Stroke and add to path for clipping at ET
      6: Fill, then stroke, and add to path for clipping at ET
      7: Add to path for clipping at ET (no fill or stroke)
    """
    if render_mode not in range(8):
        raise ValueError(f"Invalid PDF Text Rendering Mode Tr={render_mode} (expected 0..7).")

    run_path_insts: list[pikepdf.ContentStreamInstruction] = []
    first_anchor: tuple[float, float] | None = None

    for pg in positioned_glyphs:
        if first_anchor is None:
            first_anchor = (_clean_coord(pg.user_matrix[4]), _clean_coord(pg.user_matrix[5]))
        cmds = outliner.get_outline(font, pg.glyph_name)
        if cmds:
            run_path_insts.extend(build_transformed_path_instructions(cmds, pg.user_matrix))

    # Accumulate clipping geometry for ET when Tr in {4, 5, 6, 7}
    if render_mode in {4, 5, 6, 7}:
        if run_path_insts:
            accumulated_clip_paths.extend(run_path_insts)
        elif first_anchor is not None:
            # Empty/space-only clip run: degenerate empty subpath so W n properly clips to empty if needed
            accumulated_clip_paths.append(
                pikepdf.ContentStreamInstruction([first_anchor[0], first_anchor[1]], OP_MOVE)
            )

    # Invisible mode Tr == 3: preserve invisible no-op path anchor without using any font operator
    if render_mode == 3:
        if first_anchor is not None:
            return [
                pikepdf.ContentStreamInstruction([], OP_Q_PUSH),
                pikepdf.ContentStreamInstruction([first_anchor[0], first_anchor[1]], OP_MOVE),
                pikepdf.ContentStreamInstruction([], OP_ENDPATH),
                pikepdf.ContentStreamInstruction([], OP_Q_POP),
            ]
        return []

    # Pure clip mode Tr == 7: no immediate painting; clip is emitted at ET
    if render_mode == 7 or not run_path_insts:
        return []

    if render_mode in {0, 4}:
        paint_op = OP_FILL
    elif render_mode in {1, 5}:
        paint_op = OP_STROKE
    else:  # render_mode in {2, 6}
        paint_op = OP_FILL_STROKE

    out: list[pikepdf.ContentStreamInstruction] = [pikepdf.ContentStreamInstruction([], OP_Q_PUSH)]
    out.extend(run_path_insts)
    out.append(pikepdf.ContentStreamInstruction([], paint_op))
    out.append(pikepdf.ContentStreamInstruction([], OP_Q_POP))
    return out


def finalize_et_clip_instructions(
    accumulated_clip_paths: list[pikepdf.ContentStreamInstruction],
) -> list[pikepdf.ContentStreamInstruction]:
    """Emit `<accumulated_clip_paths> W n` at `ET` in the enclosing graphics state scope."""
    if not accumulated_clip_paths:
        return []
    out = list(accumulated_clip_paths)
    out.append(pikepdf.ContentStreamInstruction([], OP_CLIP))
    out.append(pikepdf.ContentStreamInstruction([], OP_ENDPATH))
    return out
