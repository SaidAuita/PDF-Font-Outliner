"""Extraction of embedded font programs (TrueType, OpenType CFF/CFF2, Type1C, Type 1, CIDFont, Type 3)."""

from __future__ import annotations

import io
import logging
import struct
from dataclasses import dataclass, field
from typing import Any

import pikepdf
from fontTools import t1Lib
from fontTools.cffLib import CFFFontSet
from fontTools.ttLib import TTFont

from app.core.graphics_state import IDENTITY_MATRIX, Matrix, mat_mul, transform_point

# Suppress noisy fontTools timestamp warnings on subsetted prepress fonts
logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)


class FontExtractionError(Exception):
    """Raised when an embedded font cannot be extracted or is missing."""


class UnembeddedFontError(FontExtractionError):
    """Raised when a PDF font is not embedded (system font substitution is strictly prohibited)."""


class Type3UnsupportedError(FontExtractionError):
    """Raised when encountering a Type 3 procedural font requiring diagnostic handling."""

    def __init__(self, message: str, diagnostic: Type3DiagnosticInfo) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic


@dataclass
class Type3DiagnosticInfo:
    """Detailed diagnostic inspection of a PDF Type 3 procedural font."""

    resource_name: str
    base_font: str
    font_bbox: list[float]
    font_matrix: Matrix
    glyph_count: int
    glyph_names: list[str]
    contains_raster_images: bool
    contains_color_operators: bool
    pure_vector_glyphs: bool


@dataclass
class ExtractedFont:
    """In-memory representation of an extracted embedded PDF font ready for glyph mapping & outlining."""

    resource_name: str
    pdf_subtype: str
    descendant_subtype: str | None
    base_font: str
    outline_format: str  # truetype | opentype_cff | opentype_cff2 | cff_type1c | cff_cid | type1
    font_matrix: Matrix
    units_per_em: float
    glyph_set: Any
    glyph_order: list[str]
    pdf_font_dict: pikepdf.Dictionary
    descendant_font_dict: pikepdf.Dictionary | None = None
    ttfont: TTFont | None = None
    cff_top: Any | None = None
    t1font: t1Lib.T1Font | None = None
    is_cid_keyed_cff: bool = False
    cid_to_glyph_name: dict[int, str] = field(default_factory=dict)
    intrinsic_encoding: dict[int, str] = field(default_factory=dict)
    hmtx_widths_1000: dict[str, float] = field(default_factory=dict)


class FontExtractorCache:
    """Per-document cache of extracted fonts keyed by PDF indirect object `(obj, gen)`."""

    def __init__(self) -> None:
        self._by_objgen: dict[tuple[int, int], ExtractedFont] = {}

    def extract(self, resource_name: str, font_dict: pikepdf.Dictionary) -> ExtractedFont:
        og = font_dict.objgen
        if og != (0, 0) and og in self._by_objgen:
            return self._by_objgen[og]
        extracted = extract_font(resource_name, font_dict)
        if og != (0, 0):
            self._by_objgen[og] = extracted
        return extracted


def inspect_type3_font(resource_name: str, font_dict: pikepdf.Dictionary) -> Type3DiagnosticInfo:
    """Analyze a `/Type3` procedural font dictionary without rasterizing or altering it."""
    base_font = str(font_dict.get("/BaseFont", font_dict.get("/Name", "<Type3>"))).lstrip("/")
    bbox_raw = font_dict.get("/FontBBox", [0, 0, 0, 0])
    bbox = [float(x) for x in bbox_raw]
    fm_raw = font_dict.get("/FontMatrix", [0.001, 0, 0, 0.001, 0, 0])
    fm: Matrix = tuple(float(x) for x in fm_raw)  # type: ignore[assignment]

    char_procs = font_dict.get("/CharProcs")
    glyph_names: list[str] = []
    has_images = False
    has_color = False

    if isinstance(char_procs, pikepdf.Dictionary):
        for gname, proc_stream in char_procs.items():
            glyph_names.append(str(gname).lstrip("/"))
            if isinstance(proc_stream, pikepdf.Stream):
                for _, op in pikepdf.parse_content_stream(proc_stream):
                    op_s = str(op)
                    if op_s in {"BI", "ID", "EI", "Do"}:
                        has_images = True
                    elif op_s in {"g", "G", "rg", "RG", "k", "K", "cs", "CS", "sc", "SC", "scn", "SCN"}:
                        has_color = True

    return Type3DiagnosticInfo(
        resource_name=resource_name,
        base_font=base_font,
        font_bbox=bbox,
        font_matrix=fm,
        glyph_count=len(glyph_names),
        glyph_names=sorted(glyph_names),
        contains_raster_images=has_images,
        contains_color_operators=has_color,
        pure_vector_glyphs=(not has_images),
    )


def extract_font(resource_name: str, font_dict: pikepdf.Dictionary) -> ExtractedFont:
    """Extract embedded font outlines and metadata from a PDF Font dictionary.

    Strictly refuses to substitute missing/unembedded fonts with OS system fonts.
    """
    subtype = str(font_dict.get("/Subtype", ""))
    base_font = str(font_dict.get("/BaseFont", "")).lstrip("/")

    if subtype == "/Type3":
        diag = inspect_type3_font(resource_name, font_dict)
        if diag.pure_vector_glyphs and not diag.contains_color_operators and diag.glyph_count > 0:
            return _load_type3_vector_font(resource_name, font_dict, diag)
        raise Type3UnsupportedError(
            f"Font {resource_name} ({diag.base_font}) is a Type 3 procedural font "
            f"({diag.glyph_count} CharProcs, pure_vector={diag.pure_vector_glyphs}, "
            f"has_color={diag.contains_color_operators}).",
            diagnostic=diag,
        )

    descendant_dict: pikepdf.Dictionary | None = None
    descendant_subtype: str | None = None
    target_dict = font_dict

    if subtype == "/Type0":
        dfs = font_dict.get("/DescendantFonts")
        if not isinstance(dfs, pikepdf.Array) or len(dfs) == 0 or not isinstance(dfs[0], pikepdf.Dictionary):
            raise FontExtractionError(
                f"Type0 font {resource_name} ({base_font}) is missing valid /DescendantFonts."
            )
        descendant_dict = dfs[0]
        descendant_subtype = str(descendant_dict.get("/Subtype", ""))
        if not base_font:
            base_font = str(descendant_dict.get("/BaseFont", "")).lstrip("/")
        target_dict = descendant_dict

    fd = target_dict.get("/FontDescriptor")
    if not isinstance(fd, pikepdf.Dictionary):
        raise UnembeddedFontError(
            f"Font {resource_name} ({base_font}, subtype={subtype}) has no /FontDescriptor (not embedded)."
        )

    if "/FontFile2" in fd:
        raw = fd.FontFile2.read_bytes()
        return _load_sfnt_font(
            raw=raw,
            resource_name=resource_name,
            pdf_subtype=subtype,
            descendant_subtype=descendant_subtype,
            base_font=base_font,
            pdf_font_dict=font_dict,
            descendant_font_dict=descendant_dict,
        )

    if "/FontFile3" in fd:
        ff3_stream = fd.FontFile3
        ff3_subtype = str(ff3_stream.get("/Subtype", ""))
        raw = ff3_stream.read_bytes()
        # Check whether FontFile3 is an OpenType SFNT container (`OTTO`, `\x00\x01\x00\x00`, `true`)
        if ff3_subtype == "/OpenType" or raw[:4] in {b"OTTO", b"\x00\x01\x00\x00", b"true"}:
            return _load_sfnt_font(
                raw=raw,
                resource_name=resource_name,
                pdf_subtype=subtype,
                descendant_subtype=descendant_subtype,
                base_font=base_font,
                pdf_font_dict=font_dict,
                descendant_font_dict=descendant_dict,
            )
        # Standalone CFF program (/Type1C or /CIDFontType0C)
        return _load_standalone_cff_font(
            raw=raw,
            ff3_subtype=ff3_subtype,
            resource_name=resource_name,
            pdf_subtype=subtype,
            descendant_subtype=descendant_subtype,
            base_font=base_font,
            pdf_font_dict=font_dict,
            descendant_font_dict=descendant_dict,
        )

    if "/FontFile" in fd:
        ff1_stream = fd.FontFile
        raw = ff1_stream.read_bytes()
        len1 = int(ff1_stream.get("/Length1", 0))
        len2 = int(ff1_stream.get("/Length2", 0))
        len3 = int(ff1_stream.get("/Length3", 0))
        return _load_type1_font(
            raw=raw,
            len1=len1,
            len2=len2,
            len3=len3,
            resource_name=resource_name,
            pdf_subtype=subtype,
            descendant_subtype=descendant_subtype,
            base_font=base_font,
            pdf_font_dict=font_dict,
            descendant_font_dict=descendant_dict,
        )

    raise UnembeddedFontError(
        f"Font {resource_name} ({base_font}, subtype={subtype}) is NOT embedded "
        f"(no /FontFile, /FontFile2, or /FontFile3 in /FontDescriptor)."
    )


def _load_sfnt_font(
    raw: bytes,
    resource_name: str,
    pdf_subtype: str,
    descendant_subtype: str | None,
    base_font: str,
    pdf_font_dict: pikepdf.Dictionary,
    descendant_font_dict: pikepdf.Dictionary | None,
) -> ExtractedFont:
    try:
        tt = TTFont(io.BytesIO(raw), lazy=True)
    except Exception as exc:
        raise FontExtractionError(f"Failed to parse SFNT font {resource_name} ({base_font}): {exc}") from exc

    upem = float(tt["head"].unitsPerEm) if "head" in tt else 1000.0
    font_matrix: Matrix = (1.0 / upem, 0.0, 0.0, 1.0 / upem, 0.0, 0.0)
    cff_top: Any | None = None
    is_cid_cff = False
    cid_to_gname: dict[int, str] = {}
    intrinsic_enc: dict[int, str] = {}

    if "CFF2" in tt:
        outline_fmt = "opentype_cff2"
        cff_top = tt["CFF2"].cff[0]
    elif "CFF " in tt:
        outline_fmt = "opentype_cff"
        cff_top = tt["CFF "].cff[0]
        if hasattr(cff_top, "FontMatrix") and cff_top.FontMatrix:
            fm = [float(v) for v in cff_top.FontMatrix]
            font_matrix = (fm[0], fm[1], fm[2], fm[3], fm[4], fm[5])
        is_cid_cff = hasattr(cff_top, "ROS") and cff_top.ROS is not None
        if is_cid_cff:
            cid_to_gname = _build_cff_cid_map(cff_top)
        else:
            intrinsic_enc = _extract_cff_intrinsic_encoding(cff_top)
    elif "glyf" in tt:
        outline_fmt = "truetype"
    else:
        raise FontExtractionError(
            f"SFNT font {resource_name} ({base_font}) contains neither 'glyf', 'CFF ', nor 'CFF2' outlines."
        )

    glyph_set = tt.getGlyphSet(location={}) if "fvar" in tt else tt.getGlyphSet()
    glyph_order = list(tt.getGlyphOrder())

    hmtx_1000: dict[str, float] = {}
    if "hmtx" in tt:
        scale = 1000.0 / upem
        for gname, (adv, _) in tt["hmtx"].metrics.items():
            hmtx_1000[gname] = float(adv) * scale

    return ExtractedFont(
        resource_name=resource_name,
        pdf_subtype=pdf_subtype,
        descendant_subtype=descendant_subtype,
        base_font=base_font,
        outline_format=outline_fmt,
        font_matrix=font_matrix,
        units_per_em=upem,
        glyph_set=glyph_set,
        glyph_order=glyph_order,
        pdf_font_dict=pdf_font_dict,
        descendant_font_dict=descendant_font_dict,
        ttfont=tt,
        cff_top=cff_top,
        is_cid_keyed_cff=is_cid_cff,
        cid_to_glyph_name=cid_to_gname,
        intrinsic_encoding=intrinsic_enc,
        hmtx_widths_1000=hmtx_1000,
    )


def _load_standalone_cff_font(
    raw: bytes,
    ff3_subtype: str,
    resource_name: str,
    pdf_subtype: str,
    descendant_subtype: str | None,
    base_font: str,
    pdf_font_dict: pikepdf.Dictionary,
    descendant_font_dict: pikepdf.Dictionary | None,
) -> ExtractedFont:
    try:
        cff = CFFFontSet()
        cff.decompile(io.BytesIO(raw), None)
        top = cff[0]
    except Exception as exc:
        raise FontExtractionError(
            f"Failed to parse CFF ({ff3_subtype}) font {resource_name} ({base_font}): {exc}"
        ) from exc

    fm_raw = getattr(top, "FontMatrix", [0.001, 0.0, 0.0, 0.001, 0.0, 0.0])
    fm = [float(v) for v in fm_raw]
    font_matrix: Matrix = (fm[0], fm[1], fm[2], fm[3], fm[4], fm[5])
    upem = round(1.0 / fm[0], 4) if fm[0] != 0 else 1000.0

    char_strings = top.CharStrings
    glyph_order = list(top.getGlyphOrder())
    is_cid_cff = hasattr(top, "ROS") and top.ROS is not None
    outline_fmt = "cff_cid" if (is_cid_cff or ff3_subtype == "/CIDFontType0C") else "cff_type1c"

    cid_to_gname = _build_cff_cid_map(top) if is_cid_cff else {}
    intrinsic_enc = {} if is_cid_cff else _extract_cff_intrinsic_encoding(top)

    return ExtractedFont(
        resource_name=resource_name,
        pdf_subtype=pdf_subtype,
        descendant_subtype=descendant_subtype,
        base_font=base_font,
        outline_format=outline_fmt,
        font_matrix=font_matrix,
        units_per_em=upem,
        glyph_set=char_strings,
        glyph_order=glyph_order,
        pdf_font_dict=pdf_font_dict,
        descendant_font_dict=descendant_font_dict,
        cff_top=top,
        is_cid_keyed_cff=is_cid_cff,
        cid_to_glyph_name=cid_to_gname,
        intrinsic_encoding=intrinsic_enc,
    )


def _load_type1_font(
    raw: bytes,
    len1: int,
    len2: int,
    len3: int,
    resource_name: str,
    pdf_subtype: str,
    descendant_subtype: str | None,
    base_font: str,
    pdf_font_dict: pikepdf.Dictionary,
    descendant_font_dict: pikepdf.Dictionary | None,
) -> ExtractedFont:
    """Parse an embedded Type 1 font stream (either PFB with 0x80 markers or raw PDF Length1/2/3)."""
    try:
        t1_data = _normalize_type1_stream(raw, len1, len2, len3)
        t1 = t1Lib.T1Font.__new__(t1Lib.T1Font)
        t1.data = t1_data
        t1.encoding = "latin-1"
        t1.parse()
        glyph_set = t1.getGlyphSet()
    except Exception as exc:
        raise FontExtractionError(
            f"Failed to parse Type 1 /FontFile {resource_name} ({base_font}): {exc}"
        ) from exc

    font_dict_parsed = getattr(t1, "font", {})
    fm_raw = font_dict_parsed.get("FontMatrix", [0.001, 0.0, 0.0, 0.001, 0.0, 0.0])
    fm = [float(v) for v in fm_raw]
    font_matrix: Matrix = (fm[0], fm[1], fm[2], fm[3], fm[4], fm[5])
    upem = round(1.0 / fm[0], 4) if fm[0] != 0 else 1000.0

    glyph_order = list(glyph_set.keys())
    intrinsic_enc: dict[int, str] = {}
    t1_enc = font_dict_parsed.get("Encoding")
    if isinstance(t1_enc, list):
        for code, gname in enumerate(t1_enc[:256]):
            if gname and gname != ".notdef":
                intrinsic_enc[code] = str(gname)

    return ExtractedFont(
        resource_name=resource_name,
        pdf_subtype=pdf_subtype,
        descendant_subtype=descendant_subtype,
        base_font=base_font,
        outline_format="type1",
        font_matrix=font_matrix,
        units_per_em=upem,
        glyph_set=glyph_set,
        glyph_order=glyph_order,
        pdf_font_dict=pdf_font_dict,
        descendant_font_dict=descendant_font_dict,
        t1font=t1,
        intrinsic_encoding=intrinsic_enc,
    )


def _normalize_type1_stream(raw: bytes, len1: int, len2: int, len3: int) -> bytes:
    """Convert PFB or raw PDF Type 1 stream into decrypted-ready `t1Lib` raw buffer."""
    if raw[:2] == b"\x80\x01":
        # Unpack PFB segments
        out = bytearray()
        pos = 0
        while pos + 2 <= len(raw) and raw[pos] == 0x80:
            seg_type = raw[pos + 1]
            if seg_type == 3:
                break
            if pos + 6 > len(raw):
                break
            seg_len = struct.unpack("<I", raw[pos + 2 : pos + 6])[0]
            pos += 6
            out.extend(raw[pos : pos + seg_len])
            pos += seg_len
        raw = bytes(out)
    elif len1 > 0 and len2 > 0 and len1 + len2 <= len(raw):
        ascii_head = raw[:len1]
        encrypted = raw[len1 : len1 + len2]
        trailer = raw[len1 + len2 : len1 + len2 + len3] if len3 > 0 else b"\n0000000000000000000000000000000000000000000000000000000000000000\ncleartomark\n"
        raw = ascii_head + encrypted + trailer

    chunks = t1Lib.findEncryptedChunks(raw)
    parts: list[bytes] = []
    for is_enc, chunk in chunks:
        if is_enc and t1Lib.isHex(chunk[:4]):
            parts.append(t1Lib.deHexString(chunk))
        else:
            parts.append(chunk)
    return b"".join(parts)


def _build_cff_cid_map(top: Any) -> dict[int, str]:
    """Map integer CIDs to `CharStrings` glyph names for CID-keyed CFF fonts."""
    cid_map: dict[int, str] = {0: ".notdef"}
    charset = getattr(top, "charset", None)
    if isinstance(charset, list):
        for gname in charset:
            if gname == ".notdef":
                cid_map[0] = ".notdef"
            elif isinstance(gname, str) and gname.startswith("cid"):
                try:
                    cid_num = int(gname[3:])
                    cid_map[cid_num] = gname
                except ValueError:
                    pass
    return cid_map


def _extract_cff_intrinsic_encoding(top: Any) -> dict[int, str]:
    """Extract intrinsic code->glyph_name encoding from non-CID CFF TopDict."""
    enc_map: dict[int, str] = {}
    enc = getattr(top, "Encoding", None)
    if isinstance(enc, list):
        for code, gname in enumerate(enc[:256]):
            if isinstance(gname, str) and gname != ".notdef":
                enc_map[code] = gname
    elif enc == 0:
        from fontTools.encodings.StandardEncoding import StandardEncoding

        for code, gname in enumerate(StandardEncoding):
            if gname and gname != ".notdef":
                enc_map[code] = gname
    return enc_map


class _Type3VectorGlyph:
    """Adapter exposing a `.draw(pen)` method for pure-vector PDF Type 3 CharProc streams."""

    def __init__(self, stream: pikepdf.Stream) -> None:
        self._stream = stream

    def draw(self, pen: Any) -> None:
        ctm: Matrix = IDENTITY_MATRIX
        ctm_stack: list[Matrix] = []
        curr_pt: tuple[float, float] = (0.0, 0.0)

        for operands, op in pikepdf.parse_content_stream(self._stream):
            op_s = str(op)
            if op_s == "q":
                ctm_stack.append(ctm)
            elif op_s == "Q":
                if ctm_stack:
                    ctm = ctm_stack.pop()
            elif op_s == "cm" and len(operands) >= 6:
                m: Matrix = tuple(float(x) for x in operands[:6])  # type: ignore[assignment]
                ctm = mat_mul(m, ctm)
            elif op_s == "m" and len(operands) >= 2:
                pt = transform_point(float(operands[0]), float(operands[1]), ctm)
                pen.moveTo(pt)
                curr_pt = pt
            elif op_s == "l" and len(operands) >= 2:
                pt = transform_point(float(operands[0]), float(operands[1]), ctm)
                pen.lineTo(pt)
                curr_pt = pt
            elif op_s == "c" and len(operands) >= 6:
                p1 = transform_point(float(operands[0]), float(operands[1]), ctm)
                p2 = transform_point(float(operands[2]), float(operands[3]), ctm)
                p3 = transform_point(float(operands[4]), float(operands[5]), ctm)
                pen.curveTo(p1, p2, p3)
                curr_pt = p3
            elif op_s == "v" and len(operands) >= 4:
                # Shorthand cubic: first control point equals current point
                p2 = transform_point(float(operands[0]), float(operands[1]), ctm)
                p3 = transform_point(float(operands[2]), float(operands[3]), ctm)
                pen.curveTo(curr_pt, p2, p3)
                curr_pt = p3
            elif op_s == "y" and len(operands) >= 4:
                # Shorthand cubic: second control point equals endpoint
                p1 = transform_point(float(operands[0]), float(operands[1]), ctm)
                p3 = transform_point(float(operands[2]), float(operands[3]), ctm)
                pen.curveTo(p1, p3, p3)
                curr_pt = p3
            elif op_s == "re" and len(operands) >= 4:
                rx, ry, rw, rh = (float(operands[0]), float(operands[1]), float(operands[2]), float(operands[3]))
                p0 = transform_point(rx, ry, ctm)
                p1 = transform_point(rx + rw, ry, ctm)
                p2 = transform_point(rx + rw, ry + rh, ctm)
                p3 = transform_point(rx, ry + rh, ctm)
                pen.moveTo(p0)
                pen.lineTo(p1)
                pen.lineTo(p2)
                pen.lineTo(p3)
                pen.closePath()
                curr_pt = p0
            elif op_s in {"h", "b", "b*", "s"}:
                pen.closePath()


def _load_type3_vector_font(
    resource_name: str,
    font_dict: pikepdf.Dictionary,
    diag: Type3DiagnosticInfo,
) -> ExtractedFont:
    """Load a monochrome pure-vector PDF Type 3 font for direct outline conversion."""
    char_procs = font_dict.get("/CharProcs")
    assert isinstance(char_procs, pikepdf.Dictionary)
    glyph_set: dict[str, _Type3VectorGlyph] = {}
    for gname, proc_stream in char_procs.items():
        if isinstance(proc_stream, pikepdf.Stream):
            glyph_set[str(gname).lstrip("/")] = _Type3VectorGlyph(proc_stream)

    fm = diag.font_matrix
    upem = round(1.0 / abs(fm[0]), 4) if fm[0] != 0 else 1000.0
    return ExtractedFont(
        resource_name=resource_name,
        pdf_subtype="/Type3",
        descendant_subtype=None,
        base_font=diag.base_font,
        outline_format="type3_vector",
        font_matrix=fm,
        units_per_em=upem,
        glyph_set=glyph_set,
        glyph_order=list(glyph_set.keys()),
        pdf_font_dict=font_dict,
    )
