"""Low-level PDF object traversal with cycle detection for pages, Form XObjects, and appearances."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import pikepdf


@dataclass
class ContentTarget:
    """Represents a single content-bearing PDF object and its effective `/Resources` dictionary."""

    kind: str  # "page" | "form_xobject" | "annot_appearance" | "acroform_appearance"
    label: str
    page_index: int | None
    owner: pikepdf.Object
    resources: pikepdf.Dictionary
    objgen: tuple[int, int]


def open_pdf(path: Path) -> pikepdf.Pdf:
    """Open a PDF file via pikepdf without modifying the source file."""
    return pikepdf.open(path, allow_overwriting_input=False)


def has_digital_signatures(pdf: pikepdf.Pdf) -> bool:
    """Detect whether the PDF contains digital signature fields (`/FT /Sig` or `/Type /Sig`)."""
    acroform = pdf.Root.get("/AcroForm")
    if isinstance(acroform, pikepdf.Dictionary):
        sig_flags = int(acroform.get("/SigFlags", 0))
        if sig_flags & 1:
            return True
        fields = acroform.get("/Fields", [])
        if _fields_have_sig(fields, set()):
            return True
    for page in pdf.pages:
        annots = page.get("/Annots", [])
        if isinstance(annots, pikepdf.Array):
            for annot in annots:
                if isinstance(annot, pikepdf.Dictionary):
                    if annot.get("/FT") == pikepdf.Name("/Sig"):
                        return True
                    v = annot.get("/V")
                    if isinstance(v, pikepdf.Dictionary) and v.get("/Type") == pikepdf.Name("/Sig"):
                        return True
    return False


def _fields_have_sig(fields: pikepdf.Object, visited: set[tuple[int, int]]) -> bool:
    if not isinstance(fields, pikepdf.Array):
        return False
    for field_obj in fields:
        if not isinstance(field_obj, pikepdf.Dictionary):
            continue
        og = field_obj.objgen
        if og != (0, 0):
            if og in visited:
                continue
            visited.add(og)
        if field_obj.get("/FT") == pikepdf.Name("/Sig"):
            return True
        kids = field_obj.get("/Kids")
        if kids is not None and _fields_have_sig(kids, visited):
            return True
    return False


def get_inherited_resources(page_obj: pikepdf.Object) -> pikepdf.Dictionary:
    """Resolve `/Resources` on a Page (handling inheritance from `/Parent` page tree nodes)."""
    curr = page_obj
    visited: set[tuple[int, int]] = set()
    while isinstance(curr, pikepdf.Dictionary):
        og = curr.objgen
        if og != (0, 0):
            if og in visited:
                break
            visited.add(og)
        res = curr.get("/Resources")
        if isinstance(res, pikepdf.Dictionary):
            return res
        curr = curr.get("/Parent")
    return pikepdf.Dictionary()


def iter_content_targets(
    pdf: pikepdf.Pdf,
    include_form_xobjects: bool = True,
    include_appearances: bool = True,
) -> Iterator[ContentTarget]:
    """Yield all unique content-stream targets across pages, nested Form XObjects, and appearances.

    Guarantees cycle protection and ensures shared Form XObjects / Appearance Streams
    are yielded at most once via `objgen` tracking.
    """
    visited_streams: set[tuple[int, int]] = set()

    def walk_xobjects(
        resources: pikepdf.Dictionary,
        page_idx: int | None,
        parent_label: str,
    ) -> Iterator[ContentTarget]:
        if not include_form_xobjects or "/XObject" not in resources:
            return
        xobjects = resources.get("/XObject")
        if not isinstance(xobjects, pikepdf.Dictionary):
            return
        for xname, xobj in list(xobjects.items()):
            if not isinstance(xobj, pikepdf.Stream):
                continue
            if xobj.get("/Subtype") != pikepdf.Name("/Form"):
                continue
            og = xobj.objgen
            if og != (0, 0):
                if og in visited_streams:
                    continue
                visited_streams.add(og)
            xres = xobj.get("/Resources")
            if not isinstance(xres, pikepdf.Dictionary):
                # ISO 32000-1 §8.10.2: if Form XObject omits /Resources, inherit/fallback empty dict
                xres = pikepdf.Dictionary()
            lbl = f"{parent_label} -> XObject {xname}"
            yield ContentTarget(
                kind="form_xobject",
                label=lbl,
                page_index=page_idx,
                owner=xobj,
                resources=xres,
                objgen=og,
            )
            yield from walk_xobjects(xres, page_idx, lbl)

    def walk_appearance_dict(
        ap_dict: pikepdf.Object,
        kind: str,
        page_idx: int | None,
        parent_label: str,
    ) -> Iterator[ContentTarget]:
        if not isinstance(ap_dict, pikepdf.Dictionary):
            return
        for ap_key in ("/N", "/R", "/D"):
            entry = ap_dict.get(ap_key)
            if entry is None:
                continue
            yield from _yield_ap_entry(entry, kind, page_idx, f"{parent_label}/AP{ap_key}")

    def _yield_ap_entry(
        entry: pikepdf.Object,
        kind: str,
        page_idx: int | None,
        label: str,
    ) -> Iterator[ContentTarget]:
        if isinstance(entry, pikepdf.Stream):
            og = entry.objgen
            if og != (0, 0):
                if og in visited_streams:
                    return
                visited_streams.add(og)
            ares = entry.get("/Resources")
            if not isinstance(ares, pikepdf.Dictionary):
                ares = pikepdf.Dictionary()
            yield ContentTarget(
                kind=kind,
                label=label,
                page_index=page_idx,
                owner=entry,
                resources=ares,
                objgen=og,
            )
            yield from walk_xobjects(ares, page_idx, label)
        elif isinstance(entry, pikepdf.Dictionary):
            for sub_key, sub_val in list(entry.items()):
                yield from _yield_ap_entry(sub_val, kind, page_idx, f"{label}/{sub_key}")

    for idx, page in enumerate(pdf.pages):
        page_obj = page.obj
        res = get_inherited_resources(page_obj)
        page_label = f"Page {idx + 1}"
        if "/Contents" in page_obj:
            yield ContentTarget(
                kind="page",
                label=page_label,
                page_index=idx,
                owner=page,
                resources=res,
                objgen=page_obj.objgen,
            )
        yield from walk_xobjects(res, idx, page_label)

        if include_appearances and "/Annots" in page_obj:
            annots = page_obj.get("/Annots")
            if isinstance(annots, pikepdf.Array):
                for a_idx, annot in enumerate(annots):
                    if not isinstance(annot, pikepdf.Dictionary):
                        continue
                    is_widget = annot.get("/Subtype") == pikepdf.Name("/Widget") or "/FT" in annot
                    ap_kind = "acroform_appearance" if is_widget else "annot_appearance"
                    ap = annot.get("/AP")
                    if ap is not None:
                        yield from walk_appearance_dict(
                            ap, ap_kind, idx, f"{page_label} Annot[{a_idx}]"
                        )

    if include_appearances and "/AcroForm" in pdf.Root:
        acro = pdf.Root.get("/AcroForm")
        if isinstance(acro, pikepdf.Dictionary):
            acro_res = acro.get("/DR")
            if isinstance(acro_res, pikepdf.Dictionary):
                yield from walk_xobjects(acro_res, None, "AcroForm/DR")
            fields = acro.get("/Fields")
            if isinstance(fields, pikepdf.Array):
                visited_fields: set[tuple[int, int]] = set()
                yield from _walk_acro_fields(fields, visited_fields, walk_appearance_dict)


def _walk_acro_fields(
    fields: pikepdf.Array,
    visited_fields: set[tuple[int, int]],
    walk_ap_fn,
) -> Iterator[ContentTarget]:
    for f_idx, field_obj in enumerate(fields):
        if not isinstance(field_obj, pikepdf.Dictionary):
            continue
        og = field_obj.objgen
        if og != (0, 0):
            if og in visited_fields:
                continue
            visited_fields.add(og)
        ap = field_obj.get("/AP")
        if ap is not None:
            yield from walk_ap_fn(ap, "acroform_appearance", None, f"AcroForm Field[{f_idx}]")
        kids = field_obj.get("/Kids")
        if isinstance(kids, pikepdf.Array):
            yield from _walk_acro_fields(kids, visited_fields, walk_ap_fn)
