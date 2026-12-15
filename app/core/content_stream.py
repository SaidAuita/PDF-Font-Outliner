"""Content stream parser and transactional BT..ET text-to-path rewriter."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

import pikepdf

from app.core.font_extractor import (
    ExtractedFont,
    FontExtractionError,
    FontExtractorCache,
    Type3DiagnosticInfo,
    Type3UnsupportedError,
)
from app.core.font_mapper import FontMapper, GlyphMappingError
from app.core.glyph_outliner import GlyphOutliner
from app.core.glyph_positioner import position_tj_array, position_tj_string
from app.core.graphics_state import GraphicsStateStack, Matrix
from app.core.path_generator import finalize_et_clip_instructions, generate_text_run_instructions
from app.core.text_state import TextObjectState

TEXT_STATE_OPS = {"Tc", "Tw", "Tz", "TL", "Tf", "Tr", "Ts"}
TEXT_POS_OPS = {"Tm", "Td", "TD", "T*"}
TEXT_SHOW_OPS = {"Tj", "TJ", "'", '"'}
ALL_TEXT_OPS = TEXT_STATE_OPS | TEXT_POS_OPS | TEXT_SHOW_OPS | {"BT", "ET"}


@dataclass
class StreamRewriteResult:
    """Statistics and diagnostics from rewriting a single PDF content stream."""

    modified: bool = False
    text_objects_found: int = 0
    text_objects_converted: int = 0
    unsupported_objects: int = 0
    glyphs_outlined: int = 0
    errors: list[str] = field(default_factory=list)
    type3_diagnostics: list[Type3DiagnosticInfo] = field(default_factory=list)
    new_bytes: bytes | None = None


class ContentStreamRewriter:
    """Rewrites PDF content streams in-place, replacing text objects with exact vector outline paths."""

    def __init__(
        self,
        font_cache: FontExtractorCache,
        outliner: GlyphOutliner,
    ) -> None:
        self.font_cache = font_cache
        self.outliner = outliner
        self._mapper_cache: dict[int, FontMapper] = {}

    def _get_mapper(self, font: ExtractedFont) -> FontMapper:
        fid = id(font)
        if fid not in self._mapper_cache:
            self._mapper_cache[fid] = FontMapper(font)
        return self._mapper_cache[fid]

    def rewrite_target(
        self,
        owner: pikepdf.Object,
        resources: pikepdf.Dictionary,
        location_label: str,
    ) -> StreamRewriteResult:
        """Parse and rewrite all `BT..ET` text objects in `owner` using `resources`."""
        result = StreamRewriteResult()
        raw_instructions = list(pikepdf.parse_content_stream(owner))
        if not raw_instructions:
            return result

        # Quick scan: if stream has zero text operators at all, leave stream 100% untouched!
        has_any_text_op = any(str(op) in ALL_TEXT_OPS for _, op in raw_instructions)
        if not has_any_text_op:
            return result

        fonts_dict = resources.get("/Font")
        if not isinstance(fonts_dict, pikepdf.Dictionary):
            fonts_dict = pikepdf.Dictionary()
        ext_gs_dict = resources.get("/ExtGState")
        if not isinstance(ext_gs_dict, pikepdf.Dictionary):
            ext_gs_dict = pikepdf.Dictionary()

        gs_stack = GraphicsStateStack()
        output_entries: list[tuple[bool, pikepdf.ContentStreamInstruction]] = []
        # tuple[is_outer_text_state_op, instruction]

        idx = 0
        n = len(raw_instructions)

        while idx < n:
            operands, operator = raw_instructions[idx]
            op_name = str(operator)

            if op_name == "BT":
                # Collect slice [BT ... ET]
                bt_start = idx
                idx += 1
                bt_slice: list[pikepdf.ContentStreamInstruction] = []
                while idx < n and str(raw_instructions[idx][1]) != "ET":
                    bt_slice.append(
                        pikepdf.ContentStreamInstruction(raw_instructions[idx][0], raw_instructions[idx][1])
                    )
                    idx += 1
                has_et = idx < n and str(raw_instructions[idx][1]) == "ET"
                if has_et:
                    idx += 1

                result.text_objects_found += 1
                converted_ok, replacement_insts, glyphs_cnt, err_msg, t3_diag, updated_gs = (
                    self._convert_bt_et_transaction(
                        bt_slice=bt_slice,
                        gs_stack=gs_stack,
                        fonts_dict=fonts_dict,
                        ext_gs_dict=ext_gs_dict,
                        location_label=location_label,
                        bt_index=result.text_objects_found,
                    )
                )

                if converted_ok:
                    gs_stack = updated_gs
                    result.text_objects_converted += 1
                    result.glyphs_outlined += glyphs_cnt
                    result.modified = True
                    for r_inst in replacement_insts:
                        output_entries.append((False, r_inst))
                else:
                    result.unsupported_objects += 1
                    if err_msg:
                        result.errors.append(err_msg)
                    if t3_diag is not None:
                        result.type3_diagnostics.append(t3_diag)
                    # Synchronize persistent text-state params modified by earlier converted BT..ET blocks
                    if result.text_objects_converted > 0:
                        for sync_inst in self._emit_persistent_text_state_sync(gs_stack):
                            output_entries.append((False, sync_inst))
                    # Replay state updates without mutating original BT..ET slice
                    for orig_i in range(bt_start, idx):
                        orig_ops, orig_op = raw_instructions[orig_i]
                        self._apply_general_state_op(str(orig_op), orig_ops, gs_stack, ext_gs_dict)
                        output_entries.append(
                            (False, pikepdf.ContentStreamInstruction(orig_ops, orig_op))
                        )
            else:
                self._apply_general_state_op(op_name, operands, gs_stack, ext_gs_dict)
                is_outer_ts = op_name in TEXT_STATE_OPS
                if is_outer_ts:
                    result.modified = True
                output_entries.append(
                    (is_outer_ts, pikepdf.ContentStreamInstruction(operands, operator))
                )
                idx += 1

        # Strip outer text-state operators (Tf, Tc, etc.) ONLY when zero unsupported BT..ET remain
        if result.unsupported_objects == 0:
            final_insts = [inst for is_outer_ts, inst in output_entries if not is_outer_ts]
        else:
            final_insts = [inst for _, inst in output_entries]

        if result.modified:
            result.new_bytes = pikepdf.unparse_content_stream(final_insts)

        return result

    def _convert_bt_et_transaction(
        self,
        bt_slice: list[pikepdf.ContentStreamInstruction],
        gs_stack: GraphicsStateStack,
        fonts_dict: pikepdf.Dictionary,
        ext_gs_dict: pikepdf.Dictionary,
        location_label: str,
        bt_index: int,
    ) -> tuple[
        bool,
        list[pikepdf.ContentStreamInstruction],
        int,
        str | None,
        Type3DiagnosticInfo | None,
        GraphicsStateStack,
    ]:
        """Transactionally convert a single `BT..ET` block into vector path instructions."""
        work_gs = deepcopy(gs_stack)
        text_obj = TextObjectState()
        text_obj.begin_text()

        replacement: list[pikepdf.ContentStreamInstruction] = []
        clip_accumulator: list[pikepdf.ContentStreamInstruction] = []
        glyphs_count = 0

        try:
            for inst in bt_slice:
                operands = inst.operands
                op_name = str(inst.operator)

                if op_name in TEXT_STATE_OPS:
                    self._apply_text_state_op(op_name, operands, work_gs)
                elif op_name == "Tm":
                    m: Matrix = tuple(float(x) for x in operands[:6])  # type: ignore[assignment]
                    text_obj.set_text_matrix(m)
                elif op_name == "Td":
                    text_obj.move_text(float(operands[0]), float(operands[1]))
                elif op_name == "TD":
                    text_obj.move_text_set_leading(
                        float(operands[0]), float(operands[1]), work_gs.current.text
                    )
                elif op_name == "T*":
                    text_obj.next_line(work_gs.current.text)
                elif op_name in TEXT_SHOW_OPS:
                    tparams = work_gs.current.text
                    if not tparams.font_name:
                        raise FontExtractionError("Text-showing operator encountered before Tf font selection.")
                    f_obj = fonts_dict.get(tparams.font_name)
                    if not isinstance(f_obj, pikepdf.Dictionary):
                        raise FontExtractionError(
                            f"Font resource {tparams.font_name} not found in /Resources/Font."
                        )

                    extracted_font = self.font_cache.extract(tparams.font_name, f_obj)
                    mapper = self._get_mapper(extracted_font)

                    if op_name == "Tj":
                        raw_str = bytes(operands[0])
                        positioned = position_tj_string(
                            raw_str, extracted_font, mapper, text_obj, tparams
                        )
                    elif op_name == "TJ":
                        positioned = position_tj_array(
                            operands[0], extracted_font, mapper, text_obj, tparams
                        )
                    elif op_name == "'":
                        text_obj.next_line(tparams)
                        raw_str = bytes(operands[0])
                        positioned = position_tj_string(
                            raw_str, extracted_font, mapper, text_obj, tparams
                        )
                    else:  # op_name == '"'
                        tparams.word_space = float(operands[0])
                        tparams.char_space = float(operands[1])
                        text_obj.next_line(tparams)
                        raw_str = bytes(operands[2])
                        positioned = position_tj_string(
                            raw_str, extracted_font, mapper, text_obj, tparams
                        )

                    glyphs_count += len(positioned)
                    run_insts = generate_text_run_instructions(
                        positioned_glyphs=positioned,
                        font=extracted_font,
                        outliner=self.outliner,
                        render_mode=tparams.render_mode,
                        accumulated_clip_paths=clip_accumulator,
                    )
                    replacement.extend(run_insts)
                else:
                    # Inline non-text graphics state or marked-content op inside BT..ET (e.g. k, rg, scn, gs, w, BDC/EMC)
                    self._apply_general_state_op(op_name, operands, work_gs, ext_gs_dict)
                    replacement.append(inst)

            text_obj.end_text()
            if clip_accumulator:
                replacement.extend(finalize_et_clip_instructions(clip_accumulator))

            return True, replacement, glyphs_count, None, None, work_gs

        except Type3UnsupportedError as exc:
            msg = f"[{location_label} BT#{bt_index}] {exc}"
            return False, [], 0, msg, exc.diagnostic, gs_stack
        except (FontExtractionError, GlyphMappingError, ValueError) as exc:
            msg = f"[{location_label} BT#{bt_index}] {exc}"
            return False, [], 0, msg, None, gs_stack

    def _emit_persistent_text_state_sync(
        self,
        gs_stack: GraphicsStateStack,
    ) -> list[pikepdf.ContentStreamInstruction]:
        """Emit current persistent text state params before an unconverted fallback BT..ET block."""
        tp = gs_stack.current.text
        insts = [
            pikepdf.ContentStreamInstruction([tp.char_space], pikepdf.Operator("Tc")),
            pikepdf.ContentStreamInstruction([tp.word_space], pikepdf.Operator("Tw")),
            pikepdf.ContentStreamInstruction([tp.horiz_scaling], pikepdf.Operator("Tz")),
            pikepdf.ContentStreamInstruction([tp.leading], pikepdf.Operator("TL")),
            pikepdf.ContentStreamInstruction([tp.render_mode], pikepdf.Operator("Tr")),
            pikepdf.ContentStreamInstruction([tp.rise], pikepdf.Operator("Ts")),
        ]
        if tp.font_name:
            insts.append(
                pikepdf.ContentStreamInstruction(
                    [pikepdf.Name(tp.font_name), tp.font_size], pikepdf.Operator("Tf")
                )
            )
        return insts

    def _apply_text_state_op(
        self,
        op_name: str,
        operands: pikepdf.Object | list,
        gs_stack: GraphicsStateStack,
    ) -> None:
        tp = gs_stack.current.text
        if op_name == "Tc":
            tp.char_space = float(operands[0])
        elif op_name == "Tw":
            tp.word_space = float(operands[0])
        elif op_name == "Tz":
            tp.horiz_scaling = float(operands[0])
        elif op_name == "TL":
            tp.leading = float(operands[0])
        elif op_name == "Tf":
            tp.font_name = str(operands[0])
            tp.font_size = float(operands[1])
        elif op_name == "Tr":
            tp.render_mode = int(operands[0])
        elif op_name == "Ts":
            tp.rise = float(operands[0])

    def _apply_general_state_op(
        self,
        op_name: str,
        operands: pikepdf.Object | list,
        gs_stack: GraphicsStateStack,
        ext_gs_dict: pikepdf.Dictionary,
    ) -> None:
        if op_name in TEXT_STATE_OPS:
            self._apply_text_state_op(op_name, operands, gs_stack)
        elif op_name == "q":
            gs_stack.push()
        elif op_name == "Q":
            gs_stack.pop()
        elif op_name == "cm" and len(operands) >= 6:
            m: Matrix = tuple(float(x) for x in operands[:6])  # type: ignore[assignment]
            gs_stack.concat_ctm(m)
        elif op_name == "w" and operands:
            gs_stack.current.line_width = float(operands[0])
        elif op_name == "J" and operands:
            gs_stack.current.line_cap = int(operands[0])
        elif op_name == "j" and operands:
            gs_stack.current.line_join = int(operands[0])
        elif op_name == "M" and operands:
            gs_stack.current.miter_limit = float(operands[0])
        elif op_name == "gs" and operands:
            gs_name = str(operands[0])
            gs_stack.current.ext_gstate_names.append(gs_name)
            gsobj = ext_gs_dict.get(gs_name)
            if isinstance(gsobj, pikepdf.Dictionary) and "/Font" in gsobj:
                f_entry = gsobj.get("/Font")
                if isinstance(f_entry, pikepdf.Array) and len(f_entry) >= 2:
                    # ExtGState /Font contains an indirect reference; match against /Resources/Font if needed
                    gs_stack.current.text.font_size = float(f_entry[1])
        elif op_name == "CS" and operands:
            gs_stack.current.stroke_color_space = str(operands[0])
        elif op_name == "cs" and operands:
            gs_stack.current.nonstroke_color_space = str(operands[0])
        elif op_name == "G" and operands:
            gs_stack.current.stroke_color_space = "/DeviceGray"
            gs_stack.current.stroke_color = (float(operands[0]),)
        elif op_name == "g" and operands:
            gs_stack.current.nonstroke_color_space = "/DeviceGray"
            gs_stack.current.nonstroke_color = (float(operands[0]),)
        elif op_name == "RG" and len(operands) >= 3:
            gs_stack.current.stroke_color_space = "/DeviceRGB"
            gs_stack.current.stroke_color = tuple(float(x) for x in operands[:3])
        elif op_name == "rg" and len(operands) >= 3:
            gs_stack.current.nonstroke_color_space = "/DeviceRGB"
            gs_stack.current.nonstroke_color = tuple(float(x) for x in operands[:3])
        elif op_name == "K" and len(operands) >= 4:
            gs_stack.current.stroke_color_space = "/DeviceCMYK"
            gs_stack.current.stroke_color = tuple(float(x) for x in operands[:4])
        elif op_name == "k" and len(operands) >= 4:
            gs_stack.current.nonstroke_color_space = "/DeviceCMYK"
            gs_stack.current.nonstroke_color = tuple(float(x) for x in operands[:4])
