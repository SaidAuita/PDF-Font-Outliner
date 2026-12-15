"""Diagnostic inspection of font usage and residual text operators in PDF content streams."""

from __future__ import annotations

from dataclasses import dataclass, field

import pikepdf

from app.core.pdf_parser import iter_content_targets

FONT_USING_OPS = {"Tf", "Tj", "TJ", "'", '"'}


@dataclass
class ResidualFontReport:
    """Actual font & text-operator usage detected across all streams of a PDF."""

    active_font_references: set[str] = field(default_factory=set)
    remaining_bt_blocks: int = 0
    remaining_text_show_ops: int = 0
    remaining_tf_ops: int = 0
    retained_resource_font_entries: int = 0
    locations_with_residual_text: list[str] = field(default_factory=list)

    @property
    def fonts_remaining_count(self) -> int:
        return len(self.active_font_references)

    @property
    def is_completely_outlined(self) -> bool:
        return (
            self.remaining_bt_blocks == 0
            and self.remaining_text_show_ops == 0
            and self.remaining_tf_ops == 0
        )


def inspect_residual_fonts(pdf: pikepdf.Pdf) -> ResidualFontReport:
    """Scan all pages, Form XObjects, and Appearance Streams for any remaining font-using operators."""
    rep = ResidualFontReport()
    seen_res_fonts: set[tuple[int, int]] = set()

    for target in iter_content_targets(pdf, include_form_xobjects=True, include_appearances=True):
        fdict = target.resources.get("/Font")
        if isinstance(fdict, pikepdf.Dictionary):
            for _, fobj in fdict.items():
                if isinstance(fobj, pikepdf.Dictionary):
                    og = fobj.objgen
                    if og == (0, 0) or og not in seen_res_fonts:
                        if og != (0, 0):
                            seen_res_fonts.add(og)
                        rep.retained_resource_font_entries += 1

        local_has_text = False
        for operands, operator in pikepdf.parse_content_stream(target.owner):
            op_s = str(operator)
            if op_s == "BT":
                rep.remaining_bt_blocks += 1
                local_has_text = True
            elif op_s == "Tf":
                rep.remaining_tf_ops += 1
                local_has_text = True
                if operands:
                    fname = str(operands[0])
                    f_entry = fdict.get(fname) if isinstance(fdict, pikepdf.Dictionary) else None
                    if isinstance(f_entry, pikepdf.Dictionary) and f_entry.objgen != (0, 0):
                        rep.active_font_references.add(f"obj:{f_entry.objgen[0]}:{f_entry.objgen[1]}")
                    else:
                        rep.active_font_references.add(f"{target.label}:{fname}")
            elif op_s in {"Tj", "TJ", "'", '"'}:
                rep.remaining_text_show_ops += 1
                local_has_text = True

        if local_has_text:
            rep.locations_with_residual_text.append(target.label)

    return rep
