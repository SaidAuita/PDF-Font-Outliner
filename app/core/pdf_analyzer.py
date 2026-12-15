"""Comprehensive PDF Preflight Analyzer (ISO 32000-1 / PDF/X prepress inspection)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pikepdf

from app.core.pdf_parser import has_digital_signatures, iter_content_targets, open_pdf

SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")

TEXT_SHOWING_OPS = {"Tj", "TJ", "'", '"'}
COLOR_OPS_CMYK = {"k", "K"}
COLOR_OPS_RGB = {"rg", "RG"}
COLOR_OPS_GRAY = {"g", "G"}


@dataclass
class PageGeometryInfo:
    page_number: int
    media_box: list[float]
    crop_box: list[float] | None = None
    bleed_box: list[float] | None = None
    trim_box: list[float] | None = None
    art_box: list[float] | None = None
    user_unit: float = 1.0
    rotation: int = 0
    has_transparency_group: bool = False


@dataclass
class FontSummaryInfo:
    resource_name: str
    location: str
    objgen: tuple[int, int]
    subtype: str
    base_font: str
    encoding: str
    is_embedded: bool
    is_subset: bool
    embedded_format: str | None
    descendant_subtype: str | None = None
    has_to_unicode: bool = False


@dataclass
class PreflightReport:
    file_path: str
    pdf_version: str
    is_encrypted: bool
    has_digital_signatures: bool
    page_count: int
    pages: list[PageGeometryInfo] = field(default_factory=list)
    fonts: list[FontSummaryInfo] = field(default_factory=list)
    unique_font_count: int = 0
    unembedded_fonts: list[str] = field(default_factory=list)
    type3_fonts: list[str] = field(default_factory=list)
    text_objects_total: int = 0
    text_objects_in_pages: int = 0
    text_objects_in_forms: int = 0
    text_objects_in_appearances: int = 0
    text_showing_ops_total: int = 0
    form_xobjects_count: int = 0
    image_xobjects_count: int = 0
    interactive_acroform_fields: int = 0
    annotations_count: int = 0
    color_spaces: list[str] = field(default_factory=list)
    spot_colors: list[str] = field(default_factory=list)
    output_intents: list[dict[str, str]] = field(default_factory=list)
    has_overprint: bool = False
    overprint_modes: list[int] = field(default_factory=list)
    has_transparency_groups: bool = False
    has_soft_masks: bool = False
    blend_modes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_pdf(pdf_path: Path) -> PreflightReport:
    """Perform non-destructive preflight analysis on `pdf_path` and return a `PreflightReport`."""
    with open_pdf(pdf_path) as pdf:
        return analyze_open_pdf(pdf, str(pdf_path))


def analyze_open_pdf(pdf: pikepdf.Pdf, file_label: str = "<memory>") -> PreflightReport:
    """Inspect an open `pikepdf.Pdf` instance."""
    report = PreflightReport(
        file_path=file_label,
        pdf_version=str(pdf.pdf_version),
        is_encrypted=bool(pdf.is_encrypted),
        has_digital_signatures=has_digital_signatures(pdf),
        page_count=len(pdf.pages),
    )

    if report.is_encrypted:
        report.warnings.append("PDF uses encryption dictionary.")
    if report.has_digital_signatures:
        report.warnings.append(
            "PDF contains digital signature(s); modifying content streams will invalidate signatures."
        )

    # OutputIntents
    if "/OutputIntents" in pdf.Root and isinstance(pdf.Root.OutputIntents, pikepdf.Array):
        for oi in pdf.Root.OutputIntents:
            if isinstance(oi, pikepdf.Dictionary):
                oi_info = {
                    "subtype": str(oi.get("/S", "")),
                    "condition_identifier": str(oi.get("/OutputConditionIdentifier", "")),
                    "info": str(oi.get("/Info", "")),
                    "has_dest_profile": str("/DestOutputProfile" in oi),
                }
                report.output_intents.append(oi_info)

    # Interactive AcroForm check
    if "/AcroForm" in pdf.Root and isinstance(pdf.Root.AcroForm, pikepdf.Dictionary):
        fields = pdf.Root.AcroForm.get("/Fields")
        if isinstance(fields, pikepdf.Array):
            report.interactive_acroform_fields = len(fields)
            if len(fields) > 0:
                report.warnings.append(
                    f"Document contains {len(fields)} AcroForm interactive field(s)."
                )

    color_spaces_set: set[str] = set()
    spot_colors_set: set[str] = set()
    blend_modes_set: set[str] = set()
    overprint_modes_set: set[int] = set()
    seen_font_objgens: set[tuple[int, int]] = set()
    seen_image_objgens: set[tuple[int, int]] = set()

    # Page geometry & page-level metadata
    for idx, page in enumerate(pdf.pages):
        p_obj = page.obj
        has_tg = False
        group = p_obj.get("/Group")
        if isinstance(group, pikepdf.Dictionary) and group.get("/S") == pikepdf.Name("/Transparency"):
            has_tg = True
            report.has_transparency_groups = True
            cs = group.get("/CS")
            if cs is not None:
                _collect_colorspace(cs, color_spaces_set, spot_colors_set)

        annots = p_obj.get("/Annots")
        if isinstance(annots, pikepdf.Array):
            report.annotations_count += len(annots)

        geom = PageGeometryInfo(
            page_number=idx + 1,
            media_box=_box_to_floats(page.mediabox),
            crop_box=_box_to_floats(p_obj.get("/CropBox")),
            bleed_box=_box_to_floats(p_obj.get("/BleedBox")),
            trim_box=_box_to_floats(p_obj.get("/TrimBox")),
            art_box=_box_to_floats(p_obj.get("/ArtBox")),
            user_unit=float(p_obj.get("/UserUnit", 1.0)),
            rotation=int(p_obj.get("/Rotate", 0)),
            has_transparency_group=has_tg,
        )
        report.pages.append(geom)

    # Walk all content targets (Pages, Form XObjects, Appearance Streams)
    for target in iter_content_targets(pdf, include_form_xobjects=True, include_appearances=True):
        if target.kind == "form_xobject":
            report.form_xobjects_count += 1
            if isinstance(target.owner, pikepdf.Stream):
                grp = target.owner.get("/Group")
                if isinstance(grp, pikepdf.Dictionary) and grp.get("/S") == pikepdf.Name("/Transparency"):
                    report.has_transparency_groups = True
                    if "/CS" in grp:
                        _collect_colorspace(grp.get("/CS"), color_spaces_set, spot_colors_set)

        _inspect_resources(
            target.resources,
            target.label,
            report,
            seen_font_objgens,
            seen_image_objgens,
            color_spaces_set,
            spot_colors_set,
            blend_modes_set,
            overprint_modes_set,
        )

        # Inspect content stream operators
        instructions = pikepdf.parse_content_stream(target.owner)
        bt_count = 0
        show_count = 0
        for operands, operator in instructions:
            op_name = str(operator)
            if op_name == "BT":
                bt_count += 1
            elif op_name in TEXT_SHOWING_OPS:
                show_count += 1
            elif op_name in COLOR_OPS_CMYK:
                color_spaces_set.add("DeviceCMYK")
            elif op_name in COLOR_OPS_RGB:
                color_spaces_set.add("DeviceRGB")
            elif op_name in COLOR_OPS_GRAY:
                color_spaces_set.add("DeviceGray")
            elif op_name in {"CS", "cs"} and operands:
                cs_name = str(operands[0])
                if cs_name in {"/DeviceCMYK", "/DeviceRGB", "/DeviceGray"}:
                    color_spaces_set.add(cs_name.lstrip("/"))

        report.text_objects_total += bt_count
        report.text_showing_ops_total += show_count
        if target.kind == "page":
            report.text_objects_in_pages += bt_count
        elif target.kind == "form_xobject":
            report.text_objects_in_forms += bt_count
        else:
            report.text_objects_in_appearances += bt_count

    report.unique_font_count = len(seen_font_objgens) if seen_font_objgens else len(report.fonts)
    report.color_spaces = sorted(color_spaces_set)
    report.spot_colors = sorted(spot_colors_set)
    report.blend_modes = sorted(blend_modes_set)
    report.overprint_modes = sorted(overprint_modes_set)

    if report.unembedded_fonts:
        report.warnings.append(
            f"Unembedded fonts detected ({len(report.unembedded_fonts)}): {', '.join(report.unembedded_fonts)}"
        )
    if report.type3_fonts:
        report.warnings.append(
            f"Type 3 procedural fonts detected ({len(report.type3_fonts)}): {', '.join(report.type3_fonts)}"
        )

    return report


def _box_to_floats(box_obj: Any) -> list[float] | None:
    if box_obj is None:
        return None
    return [round(float(x), 4) for x in box_obj]


def _inspect_resources(
    resources: pikepdf.Dictionary,
    location: str,
    report: PreflightReport,
    seen_font_objgens: set[tuple[int, int]],
    seen_image_objgens: set[tuple[int, int]],
    color_spaces_set: set[str],
    spot_colors_set: set[str],
    blend_modes_set: set[str],
    overprint_modes_set: set[int],
) -> None:
    # Fonts
    fonts_dict = resources.get("/Font")
    if isinstance(fonts_dict, pikepdf.Dictionary):
        for fname, fobj in fonts_dict.items():
            if not isinstance(fobj, pikepdf.Dictionary):
                continue
            og = fobj.objgen
            is_new = og == (0, 0) or og not in seen_font_objgens
            if og != (0, 0):
                seen_font_objgens.add(og)
            if is_new:
                finfo = _summarize_font_dict(str(fname), location, fobj)
                report.fonts.append(finfo)
                if not finfo.is_embedded and finfo.subtype != "/Type3":
                    report.unembedded_fonts.append(f"{finfo.base_font} ({finfo.resource_name})")
                if finfo.subtype == "/Type3":
                    report.type3_fonts.append(f"{finfo.base_font or '<Type3>'} ({finfo.resource_name})")

    # ColorSpaces
    cs_dict = resources.get("/ColorSpace")
    if isinstance(cs_dict, pikepdf.Dictionary):
        for _, csobj in cs_dict.items():
            _collect_colorspace(csobj, color_spaces_set, spot_colors_set)

    # ExtGState (Overprint, SoftMask, BlendMode, Transparency)
    gs_dict = resources.get("/ExtGState")
    if isinstance(gs_dict, pikepdf.Dictionary):
        for _, gsobj in gs_dict.items():
            if not isinstance(gsobj, pikepdf.Dictionary):
                continue
            if bool(gsobj.get("/OP", False)) or bool(gsobj.get("/op", False)):
                report.has_overprint = True
            if "/OPM" in gsobj:
                opm = int(gsobj.get("/OPM", 0))
                overprint_modes_set.add(opm)
                if opm != 0 and (bool(gsobj.get("/OP", False)) or bool(gsobj.get("/op", False))):
                    report.has_overprint = True
            smask = gsobj.get("/SMask")
            if smask is not None and smask != pikepdf.Name("/None"):
                report.has_soft_masks = True
            bm = gsobj.get("/BM")
            if bm is not None:
                bm_str = str(bm).lstrip("/")
                if bm_str and bm_str != "Normal":
                    blend_modes_set.add(bm_str)
            ca_stroke = float(gsobj.get("/CA", 1.0))
            ca_fill = float(gsobj.get("/ca", 1.0))
            if ca_stroke < 1.0 or ca_fill < 1.0:
                report.has_transparency_groups = True

    # XObjects (Images + Image SoftMasks / ColorSpaces)
    xo_dict = resources.get("/XObject")
    if isinstance(xo_dict, pikepdf.Dictionary):
        for _, xobj in xo_dict.items():
            if not isinstance(xobj, pikepdf.Stream):
                continue
            if xobj.get("/Subtype") == pikepdf.Name("/Image"):
                og = xobj.objgen
                if og == (0, 0) or og not in seen_image_objgens:
                    if og != (0, 0):
                        seen_image_objgens.add(og)
                    report.image_xobjects_count += 1
                if "/ColorSpace" in xobj:
                    _collect_colorspace(xobj.get("/ColorSpace"), color_spaces_set, spot_colors_set)
                if "/SMask" in xobj:
                    report.has_soft_masks = True


def _collect_colorspace(
    cs_obj: Any,
    color_spaces_set: set[str],
    spot_colors_set: set[str],
) -> None:
    if isinstance(cs_obj, pikepdf.Name):
        color_spaces_set.add(str(cs_obj).lstrip("/"))
    elif isinstance(cs_obj, pikepdf.Array) and len(cs_obj) > 0:
        cs_type = str(cs_obj[0]).lstrip("/")
        color_spaces_set.add(cs_type)
        if cs_type == "Separation" and len(cs_obj) >= 3:
            spot_name = str(cs_obj[1]).lstrip("/")
            if spot_name not in {"All", "None"}:
                spot_colors_set.add(spot_name)
            _collect_colorspace(cs_obj[2], color_spaces_set, spot_colors_set)
        elif cs_type == "DeviceN" and len(cs_obj) >= 4:
            names = cs_obj[1]
            if isinstance(names, pikepdf.Array):
                for n in names:
                    sname = str(n).lstrip("/")
                    if sname not in {"Cyan", "Magenta", "Yellow", "Black", "None", "All"}:
                        spot_colors_set.add(sname)
            _collect_colorspace(cs_obj[2], color_spaces_set, spot_colors_set)
        elif cs_type in {"Indexed", "CalRGB", "CalGray", "Lab", "ICCBased"} and len(cs_obj) >= 2:
            if cs_type == "Indexed":
                _collect_colorspace(cs_obj[1], color_spaces_set, spot_colors_set)
            elif cs_type == "ICCBased" and isinstance(cs_obj[1], pikepdf.Stream):
                n_comp = int(cs_obj[1].get("/N", 0))
                color_spaces_set.add(f"ICCBased(N={n_comp})")


def _summarize_font_dict(resource_name: str, location: str, fobj: pikepdf.Dictionary) -> FontSummaryInfo:
    subtype = str(fobj.get("/Subtype", ""))
    base_font = str(fobj.get("/BaseFont", "")).lstrip("/")
    enc_obj = fobj.get("/Encoding")
    if isinstance(enc_obj, pikepdf.Name):
        encoding = str(enc_obj).lstrip("/")
    elif isinstance(enc_obj, pikepdf.Stream):
        encoding = f"CMapStream({enc_obj.get('/CMapName', 'Custom')})"
    elif isinstance(enc_obj, pikepdf.Dictionary):
        base_enc = str(enc_obj.get("/BaseEncoding", "Implicit")).lstrip("/")
        has_diff = "/Differences" in enc_obj
        encoding = f"Dict(Base={base_enc}, Differences={has_diff})"
    else:
        encoding = "Implicit"

    desc_subtype: str | None = None
    fd = fobj.get("/FontDescriptor")
    if subtype == "/Type0":
        dfs = fobj.get("/DescendantFonts")
        if isinstance(dfs, pikepdf.Array) and len(dfs) > 0 and isinstance(dfs[0], pikepdf.Dictionary):
            df0 = dfs[0]
            desc_subtype = str(df0.get("/Subtype", ""))
            if not base_font:
                base_font = str(df0.get("/BaseFont", "")).lstrip("/")
            fd = df0.get("/FontDescriptor")

    is_embedded = False
    embedded_format: str | None = None
    if isinstance(fd, pikepdf.Dictionary):
        if "/FontFile" in fd:
            is_embedded = True
            embedded_format = "Type1(FontFile)"
        elif "/FontFile2" in fd:
            is_embedded = True
            embedded_format = "TrueType(FontFile2)"
        elif "/FontFile3" in fd:
            is_embedded = True
            ff3 = fd.get("/FontFile3")
            ff3_sub = str(ff3.get("/Subtype", "")).lstrip("/") if isinstance(ff3, pikepdf.Stream) else "FontFile3"
            embedded_format = f"FontFile3({ff3_sub})"
    elif subtype == "/Type3":
        is_embedded = "/CharProcs" in fobj
        embedded_format = "Type3(CharProcs)" if is_embedded else None

    is_subset = bool(SUBSET_PREFIX_RE.match(base_font))
    return FontSummaryInfo(
        resource_name=resource_name,
        location=location,
        objgen=fobj.objgen,
        subtype=subtype,
        base_font=base_font,
        encoding=encoding,
        is_embedded=is_embedded,
        is_subset=is_subset,
        embedded_format=embedded_format,
        descendant_subtype=desc_subtype,
        has_to_unicode="/ToUnicode" in fobj,
    )
