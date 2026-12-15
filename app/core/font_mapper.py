"""Character code to Glyph & Metrics mapping (Simple Fonts & Type0/CIDFonts, ISO 32000-1 §9.6–9.7)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import pikepdf
from fontTools import agl
from fontTools.encodings.MacRoman import MacRoman
from fontTools.encodings.StandardEncoding import StandardEncoding

from app.core.font_extractor import ExtractedFont


class GlyphMappingError(Exception):
    """Raised when a character code cannot be unambiguously mapped to an embedded glyph."""


@dataclass(frozen=True)
class MappedGlyph:
    """Resolved glyph ready for positioning and contour extraction."""

    raw_code: bytes
    code_int: int
    glyph_name: str
    w0_em: float  # Horizontal advance in 1-em units (width_1000 / 1000.0)
    w1_em: float  # Vertical advance in 1-em units (for WMode=1, typically negative e.g. -1.0)
    vx_em: float  # Vertical origin X offset in 1-em units (for WMode=1)
    vy_em: float  # Vertical origin Y offset in 1-em units (for WMode=1)
    is_single_byte_space: bool


_UNDEFINED_CP1252 = {0x81, 0x8D, 0x8F, 0x90, 0x9D}


def _build_win_ansi_table() -> dict[int, str]:
    """ISO 32000-1 Annex D.2 WinAnsiEncoding byte -> AGL glyph name."""
    table: dict[int, str] = {}
    for b in range(32, 256):
        if b == 0x7F:
            continue
        if b in _UNDEFINED_CP1252:
            table[b] = "bullet"
            continue
        ch = bytes([b]).decode("cp1252")
        cp = ord(ch)
        gname = agl.UV2AGL.get(cp)
        if not gname:
            gname = f"uni{cp:04X}"
        table[b] = gname
    return table


WIN_ANSI_ENCODING = _build_win_ansi_table()
MAC_ROMAN_ENCODING = {
    i: name for i, name in enumerate(MacRoman) if name and name != ".notdef"
}
STANDARD_ENCODING = {
    i: name for i, name in enumerate(StandardEncoding) if name and name != ".notdef"
}


def _agl_to_unicode_codepoint(glyph_name: str) -> int | None:
    """Resolve an Adobe Glyph Name (ignoring `.alt` suffixes if needed) to a single Unicode codepoint."""
    base = glyph_name.split(".")[0]
    if base in agl.AGL2UV:
        return agl.AGL2UV[base]
    u = agl.toUnicode(base)
    if len(u) == 1:
        return ord(u)
    if base.startswith("uni") and len(base) == 7:
        try:
            return int(base[3:], 16)
        except ValueError:
            return None
    if base.startswith("u") and 5 <= len(base) <= 7:
        try:
            return int(base[1:], 16)
        except ValueError:
            return None
    return None


class ParsedCMap:
    """Minimal ISO 32000-1 / Adobe CMap parser for `/Encoding` streams on Type 0 fonts."""

    def __init__(self, wmode: int = 0) -> None:
        self.wmode: int = wmode
        self.codespace_ranges: list[tuple[int, bytes, bytes]] = []
        self.code_to_cid: dict[bytes, int] = {}
        self.is_identity: bool = False

    @classmethod
    def identity(cls, wmode: int = 0) -> ParsedCMap:
        cmap = cls(wmode=wmode)
        cmap.is_identity = True
        cmap.codespace_ranges = [(2, b"\x00\x00", b"\xff\xff")]
        return cmap

    @classmethod
    def from_stream(cls, stream: pikepdf.Stream) -> ParsedCMap:
        wmode = int(stream.get("/WMode", 0))
        text = stream.read_bytes().decode("latin-1", errors="replace")
        m_wm = re.search(r"/WMode\s+(\d+)", text)
        if m_wm:
            wmode = int(m_wm.group(1))
        cmap = cls(wmode=wmode)

        # Parse codespacerange
        for block in re.findall(r"begincodespacerange(.*?)endcodespacerange", text, flags=re.S):
            hex_tokens = re.findall(r"<([0-9A-Fa-f]+)>", block)
            for i in range(0, len(hex_tokens) - 1, 2):
                lo = bytes.fromhex(hex_tokens[i])
                hi = bytes.fromhex(hex_tokens[i + 1])
                if len(lo) == len(hi):
                    cmap.codespace_ranges.append((len(lo), lo, hi))

        # Parse cidchar / bfchar
        for block in re.findall(r"begin(?:cid|bf)char(.*?)end(?:cid|bf)char", text, flags=re.S):
            for line in block.strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                m_cid = re.match(r"<([0-9A-Fa-f]+)>\s+(\d+)", line)
                if m_cid:
                    cmap.code_to_cid[bytes.fromhex(m_cid.group(1))] = int(m_cid.group(2))
                    continue
                m_bf = re.match(r"<([0-9A-Fa-f]+)>\s+<([0-9A-Fa-f]+)>", line)
                if m_bf:
                    cmap.code_to_cid[bytes.fromhex(m_bf.group(1))] = int(m_bf.group(2), 16)

        # Parse cidrange / bfrange
        for block in re.findall(r"begin(?:cid|bf)range(.*?)end(?:cid|bf)range", text, flags=re.S):
            for line in block.strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                m_cr = re.match(r"<([0-9A-Fa-f]+)>\s+<([0-9A-Fa-f]+)>\s+(\d+)", line)
                if m_cr:
                    b_lo = bytes.fromhex(m_cr.group(1))
                    b_hi = bytes.fromhex(m_cr.group(2))
                    start_cid = int(m_cr.group(3))
                    n = len(b_lo)
                    lo_v = int.from_bytes(b_lo, "big")
                    hi_v = int.from_bytes(b_hi, "big")
                    for offset, val in enumerate(range(lo_v, hi_v + 1)):
                        cmap.code_to_cid[val.to_bytes(n, "big")] = start_cid + offset
                    continue
                m_br = re.match(r"<([0-9A-Fa-f]+)>\s+<([0-9A-Fa-f]+)>\s+<([0-9A-Fa-f]+)>", line)
                if m_br:
                    b_lo = bytes.fromhex(m_br.group(1))
                    b_hi = bytes.fromhex(m_br.group(2))
                    start_cid = int(m_br.group(3), 16)
                    n = len(b_lo)
                    lo_v = int.from_bytes(b_lo, "big")
                    hi_v = int.from_bytes(b_hi, "big")
                    for offset, val in enumerate(range(lo_v, hi_v + 1)):
                        cmap.code_to_cid[val.to_bytes(n, "big")] = start_cid + offset
                    continue
                m_arr = re.match(r"<([0-9A-Fa-f]+)>\s+<([0-9A-Fa-f]+)>\s+\[([^\]]+)\]", line)
                if m_arr:
                    b_lo = bytes.fromhex(m_arr.group(1))
                    b_hi = bytes.fromhex(m_arr.group(2))
                    n = len(b_lo)
                    lo_v = int.from_bytes(b_lo, "big")
                    hi_v = int.from_bytes(b_hi, "big")
                    arr_tokens = re.findall(r"<([0-9A-Fa-f]+)>|(\d+)", m_arr.group(3))
                    for offset, val in enumerate(range(lo_v, hi_v + 1)):
                        if offset >= len(arr_tokens):
                            break
                        hex_t, dec_t = arr_tokens[offset]
                        cid_val = int(hex_t, 16) if hex_t else int(dec_t)
                        cmap.code_to_cid[val.to_bytes(n, "big")] = cid_val

        if not cmap.codespace_ranges:
            cmap.codespace_ranges = [(2, b"\x00\x00", b"\xff\xff")]
        cmap.codespace_ranges.sort(key=lambda item: item[0])
        return cmap

    def decode_bytes(self, raw: bytes) -> list[tuple[bytes, int]]:
        """Segment raw string bytes into `(char_code_bytes, cid)` tuples."""
        if self.is_identity:
            if len(raw) % 2 != 0:
                raise GlyphMappingError(
                    f"Odd byte length ({len(raw)}) in Identity-H/V string: {raw.hex()}"
                )
            return [
                (raw[i : i + 2], int.from_bytes(raw[i : i + 2], "big"))
                for i in range(0, len(raw), 2)
            ]

        result: list[tuple[bytes, int]] = []
        pos = 0
        while pos < len(raw):
            matched = False
            for length, lo, hi in self.codespace_ranges:
                if pos + length <= len(raw):
                    chunk = raw[pos : pos + length]
                    if all(lo[k] <= chunk[k] <= hi[k] for k in range(length)):
                        if chunk not in self.code_to_cid:
                            raise GlyphMappingError(
                                f"Character code 0x{chunk.hex()} not mapped in custom CMap."
                            )
                        result.append((chunk, self.code_to_cid[chunk]))
                        pos += length
                        matched = True
                        break
            if not matched:
                raise GlyphMappingError(
                    f"Cannot segment CMap byte sequence at offset {pos}: 0x{raw[pos:pos+4].hex()}"
                )
        return result


class FontMapper:
    """Resolves raw byte strings into `MappedGlyph` items for a specific `ExtractedFont`."""

    def __init__(self, font: ExtractedFont) -> None:
        self.font = font
        self.writing_mode: int = 0

        if font.pdf_subtype == "/Type0":
            self._init_cid_font()
        else:
            self._init_simple_font()

    def _init_simple_font(self) -> None:
        fdict = self.font.pdf_font_dict
        self._simple_widths: dict[int, float] = {}
        first_char = int(fdict.get("/FirstChar", 0))
        widths_arr = fdict.get("/Widths")
        if isinstance(widths_arr, pikepdf.Array):
            for idx, val in enumerate(widths_arr):
                self._simple_widths[first_char + idx] = float(val)

        fd = fdict.get("/FontDescriptor")
        self._missing_width = (
            float(fd.get("/MissingWidth", 0.0)) if isinstance(fd, pikepdf.Dictionary) else 0.0
        )
        self._flags = int(fd.get("/Flags", 0)) if isinstance(fd, pikepdf.Dictionary) else 0

        # Build encoding table (0..255 -> glyph_name)
        enc_obj = fdict.get("/Encoding")
        self._has_explicit_encoding = enc_obj is not None
        self._encoding_table: dict[int, str] = {}

        if isinstance(enc_obj, pikepdf.Name):
            self._encoding_table = dict(_named_encoding(str(enc_obj)))
        elif isinstance(enc_obj, pikepdf.Dictionary):
            base_name = enc_obj.get("/BaseEncoding")
            if isinstance(base_name, pikepdf.Name):
                self._encoding_table = dict(_named_encoding(str(base_name)))
            elif self.font.pdf_subtype in {"/Type1", "/MMType1"} and self.font.intrinsic_encoding:
                self._encoding_table = dict(self.font.intrinsic_encoding)
            else:
                self._encoding_table = dict(STANDARD_ENCODING)

            diffs = enc_obj.get("/Differences")
            if isinstance(diffs, pikepdf.Array):
                curr_code = 0
                for item in diffs:
                    if isinstance(item, pikepdf.Name):
                        self._encoding_table[curr_code] = str(item).lstrip("/")
                        curr_code += 1
                    else:
                        curr_code = int(item)
        else:
            if self.font.intrinsic_encoding:
                self._encoding_table = dict(self.font.intrinsic_encoding)
            else:
                self._encoding_table = dict(STANDARD_ENCODING)

        # Build Unicode -> glyph_set name index for fast fallback alias resolution
        self._unicode_to_gname: dict[int, str] = {}
        self._symbolic_cmap: dict[int, str] = {}
        self._mac_cmap: dict[int, str] = {}

        if self.font.ttfont is not None and "cmap" in self.font.ttfont:
            try:
                cmap_tables = self.font.ttfont["cmap"].tables
            except Exception:
                cmap_tables = []
            for st in cmap_tables:
                try:
                    st_map = st.cmap
                except Exception:
                    # Skip malformed/truncated subset cmap subtables (e.g. broken Format 0 MacRoman)
                    continue
                if (st.platformID == 3 and st.platEncID in {1, 10}) or st.platformID == 0:
                    for cp, gname in st_map.items():
                        self._unicode_to_gname.setdefault(cp, gname)
                elif st.platformID == 3 and st.platEncID == 0:
                    self._symbolic_cmap.update(st_map)
                elif st.platformID == 1 and st.platEncID == 0:
                    self._mac_cmap.update(st_map)

        for gname in self.font.glyph_order:
            if "." not in gname:
                cp = _agl_to_unicode_codepoint(gname)
                if cp is not None:
                    self._unicode_to_gname.setdefault(cp, gname)

    def _init_cid_font(self) -> None:
        fdict = self.font.pdf_font_dict
        desc = self.font.descendant_font_dict
        assert desc is not None

        enc_obj = fdict.get("/Encoding")
        if isinstance(enc_obj, pikepdf.Name):
            enc_name = str(enc_obj)
            if enc_name == "/Identity-H":
                self._cmap = ParsedCMap.identity(wmode=0)
            elif enc_name == "/Identity-V":
                self._cmap = ParsedCMap.identity(wmode=1)
            else:
                raise GlyphMappingError(
                    f"Predefined external Adobe CMap {enc_name} on {self.font.resource_name} "
                    f"({self.font.base_font}) is not embedded."
                )
        elif isinstance(enc_obj, pikepdf.Stream):
            self._cmap = ParsedCMap.from_stream(enc_obj)
        else:
            raise GlyphMappingError(
                f"Unsupported or missing /Encoding on Type0 font {self.font.resource_name}."
            )

        self.writing_mode = self._cmap.wmode

        # Parse /CIDToGIDMap
        c2g = desc.get("/CIDToGIDMap")
        self._cid_to_gid_bytes: bytes | None = None
        if isinstance(c2g, pikepdf.Stream):
            self._cid_to_gid_bytes = c2g.read_bytes()
        elif c2g is not None and c2g != pikepdf.Name("/Identity"):
            raise GlyphMappingError(f"Unsupported /CIDToGIDMap type on {self.font.resource_name}: {c2g}")

        # Parse horizontal widths /DW and /W
        self._dw: float = float(desc.get("/DW", 1000.0))
        self._cid_widths: dict[int, float] = _parse_cid_w_array(desc.get("/W"))

        # Parse vertical metrics /DW2 and /W2 (ISO 32000-1 §9.7.4.3)
        dw2 = desc.get("/DW2")
        if isinstance(dw2, pikepdf.Array) and len(dw2) == 2:
            self._dw2_vy = float(dw2[0])
            self._dw2_w1 = float(dw2[1])
        else:
            self._dw2_vy = 880.0
            self._dw2_w1 = -1000.0
        self._cid_w2: dict[int, tuple[float, float, float]] = _parse_cid_w2_array(desc.get("/W2"))

    def decode_string(self, raw: bytes) -> list[MappedGlyph]:
        """Decode a PDF byte string from `Tj` / `TJ` into an ordered list of `MappedGlyph`s."""
        if self.font.pdf_subtype == "/Type0":
            return self._decode_cid_string(raw)
        return self._decode_simple_string(raw)

    def _decode_simple_string(self, raw: bytes) -> list[MappedGlyph]:
        mapped: list[MappedGlyph] = []
        for b in raw:
            gname = self._resolve_simple_code(b)
            if b in self._simple_widths:
                w0_1000 = self._simple_widths[b]
            elif gname in self.font.hmtx_widths_1000:
                w0_1000 = self.font.hmtx_widths_1000[gname]
            else:
                w0_1000 = self._missing_width

            mapped.append(
                MappedGlyph(
                    raw_code=bytes([b]),
                    code_int=b,
                    glyph_name=gname,
                    w0_em=w0_1000 / 1000.0,
                    w1_em=-1.0,
                    vx_em=(w0_1000 / 2000.0),
                    vy_em=0.88,
                    is_single_byte_space=(b == 0x20),
                )
            )
        return mapped

    def _resolve_simple_code(self, code: int) -> str:
        gset = self.font.glyph_set

        # TrueType symbolic without explicit /Encoding (ISO 32000-1 §9.6.6.4)
        if self.font.outline_format == "truetype" and (not self._has_explicit_encoding or (self._flags & 4)):
            if self._symbolic_cmap:
                for candidate in (code, 0xF000 + code, 0xF100 + code, 0xF200 + code):
                    if candidate in self._symbolic_cmap:
                        g = self._symbolic_cmap[candidate]
                        if g in gset:
                            return g
            if not self._has_explicit_encoding and code in self._mac_cmap:
                g = self._mac_cmap[code]
                if g in gset:
                    return g

        enc_name = self._encoding_table.get(code)

        # For Type 1 / CFF simple fonts: prefer direct glyph name match in CharStrings
        if self.font.outline_format != "truetype":
            if enc_name and enc_name in gset:
                return enc_name
            if enc_name:
                cp = _agl_to_unicode_codepoint(enc_name)
                if cp is not None and cp in self._unicode_to_gname:
                    cand = self._unicode_to_gname[cp]
                    if cand in gset:
                        return cand
            if code == 0x20 and ".notdef" in gset:
                # Whitespace fallback when subset omitted 'space' contour
                return ".notdef"
            raise GlyphMappingError(
                f"Cannot map byte 0x{code:02X} (encoding name={enc_name!r}) in font "
                f"{self.font.resource_name} ({self.font.base_font})."
            )

        # For TrueType simple fonts with /Encoding: AGL -> Unicode -> (3,1) cmap, then post name
        if enc_name:
            cp = _agl_to_unicode_codepoint(enc_name)
            if cp is not None and cp in self._unicode_to_gname:
                cand = self._unicode_to_gname[cp]
                if cand in gset:
                    return cand
            if enc_name in gset:
                return enc_name

        if code in self._mac_cmap and self._mac_cmap[code] in gset:
            return self._mac_cmap[code]
        if self._symbolic_cmap:
            for candidate in (code, 0xF000 + code):
                if candidate in self._symbolic_cmap and self._symbolic_cmap[candidate] in gset:
                    return self._symbolic_cmap[candidate]
        if code == 0x20 and ".notdef" in gset:
            return ".notdef"

        raise GlyphMappingError(
            f"Cannot map TrueType byte 0x{code:02X} (encoding name={enc_name!r}) in font "
            f"{self.font.resource_name} ({self.font.base_font})."
        )

    def _decode_cid_string(self, raw: bytes) -> list[MappedGlyph]:
        pairs = self._cmap.decode_bytes(raw)
        mapped: list[MappedGlyph] = []
        gset = self.font.glyph_set

        for code_bytes, cid in pairs:
            gname = self._resolve_cid_to_glyph_name(cid)
            if gname not in gset:
                raise GlyphMappingError(
                    f"Resolved glyph {gname!r} for CID {cid} (0x{code_bytes.hex()}) missing in "
                    f"font {self.font.resource_name} ({self.font.base_font})."
                )
            w0_1000 = self._cid_widths.get(cid, self._dw)
            if cid in self._cid_w2:
                w1_1000, vx_1000, vy_1000 = self._cid_w2[cid]
            else:
                w1_1000 = self._dw2_w1
                vx_1000 = w0_1000 / 2.0
                vy_1000 = self._dw2_vy

            mapped.append(
                MappedGlyph(
                    raw_code=code_bytes,
                    code_int=cid,
                    glyph_name=gname,
                    w0_em=w0_1000 / 1000.0,
                    w1_em=w1_1000 / 1000.0,
                    vx_em=vx_1000 / 1000.0,
                    vy_em=vy_1000 / 1000.0,
                    is_single_byte_space=(len(code_bytes) == 1 and code_bytes[0] == 0x20),
                )
            )
        return mapped

    def _resolve_cid_to_glyph_name(self, cid: int) -> str:
        if self.font.is_cid_keyed_cff:
            if cid in self.font.cid_to_glyph_name:
                return self.font.cid_to_glyph_name[cid]
            cand = f"cid{cid:05d}"
            if cand in self.font.glyph_set:
                return cand
            raise GlyphMappingError(
                f"CID {cid} not found in CID-keyed CFF font {self.font.resource_name} ({self.font.base_font})."
            )

        if self._cid_to_gid_bytes is not None:
            offset = cid * 2
            if offset + 2 > len(self._cid_to_gid_bytes):
                raise GlyphMappingError(
                    f"CID {cid} out of range of /CIDToGIDMap stream ({len(self._cid_to_gid_bytes)} bytes) "
                    f"in {self.font.resource_name}."
                )
            gid = int.from_bytes(self._cid_to_gid_bytes[offset : offset + 2], "big")
        else:
            gid = cid

        if 0 <= gid < len(self.font.glyph_order):
            return self.font.glyph_order[gid]

        raise GlyphMappingError(
            f"GID {gid} (from CID {cid}) exceeds glyph count ({len(self.font.glyph_order)}) "
            f"in {self.font.resource_name} ({self.font.base_font})."
        )


def _named_encoding(name: str) -> dict[int, str]:
    if name == "/WinAnsiEncoding":
        return WIN_ANSI_ENCODING
    if name == "/MacRomanEncoding":
        return MAC_ROMAN_ENCODING
    if name == "/StandardEncoding":
        return STANDARD_ENCODING
    return STANDARD_ENCODING


def _parse_cid_w_array(w_obj: Any) -> dict[int, float]:
    """Parse CIDFont `/W` widths array per ISO 32000-1 §9.7.4.3."""
    widths: dict[int, float] = {}
    if not isinstance(w_obj, pikepdf.Array):
        return widths
    items = list(w_obj)
    i = 0
    while i < len(items):
        c_first = int(items[i])
        if i + 1 >= len(items):
            break
        nxt = items[i + 1]
        if isinstance(nxt, pikepdf.Array):
            for offset, val in enumerate(nxt):
                widths[c_first + offset] = float(val)
            i += 2
        else:
            c_last = int(nxt)
            if i + 2 >= len(items):
                break
            w_val = float(items[i + 2])
            for cid in range(c_first, c_last + 1):
                widths[cid] = w_val
            i += 3
    return widths


def _parse_cid_w2_array(w2_obj: Any) -> dict[int, tuple[float, float, float]]:
    """Parse CIDFont `/W2` vertical metrics array per ISO 32000-1 §9.7.4.3."""
    metrics: dict[int, tuple[float, float, float]] = {}
    if not isinstance(w2_obj, pikepdf.Array):
        return metrics
    items = list(w2_obj)
    i = 0
    while i < len(items):
        c_first = int(items[i])
        if i + 1 >= len(items):
            break
        nxt = items[i + 1]
        if isinstance(nxt, pikepdf.Array):
            arr = [float(x) for x in nxt]
            for idx in range(0, len(arr) - 2, 3):
                cid = c_first + (idx // 3)
                metrics[cid] = (arr[idx], arr[idx + 1], arr[idx + 2])
            i += 2
        else:
            c_last = int(nxt)
            if i + 4 >= len(items):
                break
            w1y = float(items[i + 2])
            vx = float(items[i + 3])
            vy = float(items[i + 4])
            for cid in range(c_first, c_last + 1):
                metrics[cid] = (w1y, vx, vy)
            i += 5
    return metrics
