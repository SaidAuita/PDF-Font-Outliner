"""Deterministic test font (TTF & OTF-CFF) and sample prepress PDF generator for Phase 1 & pytest."""

from __future__ import annotations

from pathlib import Path

import pikepdf
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

TESTS_DIR = Path(__file__).resolve().parent
FONTS_DIR = TESTS_DIR / "fonts"
SAMPLES_DIR = TESTS_DIR / "pdf_samples"

from fontTools import agl

GLYPH_SPECS: dict[str, tuple[int, int]] = {
    ".notdef": (0, 600),
    "space": (0x0020, 300),
    "hyphen": (0x002D, 420),
    "period": (0x002E, 300),
    "zero": (0x0030, 560),
    "one": (0x0031, 520),
    "two": (0x0032, 560),
    "three": (0x0033, 560),
    "four": (0x0034, 560),
    "five": (0x0035, 560),
    "six": (0x0036, 560),
    "seven": (0x0037, 540),
    "eight": (0x0038, 560),
    "nine": (0x0039, 560),
}
for _cp in range(ord("A"), ord("Z") + 1):
    _ch = chr(_cp)
    _w = 740 if _ch in {"M", "W", "O", "Q"} else (580 if _ch in {"I", "J", "L", "F", "E"} else 660)
    GLYPH_SPECS[agl.UV2AGL.get(_cp, _ch)] = (_cp, _w)


def _draw_test_glyph_tt(gname: str, scale: float) -> object:
    """Draw deterministic TrueType glyphs (including quadratic curves & inner counters on 'O')."""
    pen = TTGlyphPen(None)
    s = scale
    if gname == "space":
        return pen.glyph()
    if gname == "O":
        # Outer clockwise contour with quadratic Bézier corners
        pen.moveTo((100 * s, 350 * s))
        pen.qCurveTo((100 * s, 700 * s), (370 * s, 700 * s))
        pen.qCurveTo((640 * s, 700 * s), (640 * s, 350 * s))
        pen.qCurveTo((640 * s, 0 * s), (370 * s, 0 * s))
        pen.qCurveTo((100 * s, 0 * s), (100 * s, 350 * s))
        pen.closePath()
        # Inner counter-clockwise contour
        pen.moveTo((220 * s, 350 * s))
        pen.qCurveTo((220 * s, 110 * s), (370 * s, 110 * s))
        pen.qCurveTo((520 * s, 110 * s), (520 * s, 350 * s))
        pen.qCurveTo((520 * s, 590 * s), (370 * s, 590 * s))
        pen.qCurveTo((220 * s, 590 * s), (220 * s, 350 * s))
        pen.closePath()
        return pen.glyph()
    if gname == "A":
        pen.moveTo((40 * s, 0))
        pen.lineTo((300 * s, 700 * s))
        pen.lineTo((380 * s, 700 * s))
        pen.lineTo((640 * s, 0))
        pen.lineTo((520 * s, 0))
        pen.lineTo((455 * s, 190 * s))
        pen.lineTo((225 * s, 190 * s))
        pen.lineTo((160 * s, 0))
        pen.closePath()
        # Counter
        pen.moveTo((260 * s, 290 * s))
        pen.lineTo((420 * s, 290 * s))
        pen.lineTo((340 * s, 540 * s))
        pen.closePath()
        return pen.glyph()
    if gname == "T":
        pen.moveTo((30 * s, 700 * s))
        pen.lineTo((590 * s, 700 * s))
        pen.lineTo((590 * s, 590 * s))
        pen.lineTo((365 * s, 590 * s))
        pen.lineTo((365 * s, 0))
        pen.lineTo((255 * s, 0))
        pen.lineTo((255 * s, 590 * s))
        pen.lineTo((30 * s, 590 * s))
        pen.closePath()
        return pen.glyph()
    if gname == "hyphen":
        pen.moveTo((60 * s, 320 * s))
        pen.lineTo((60 * s, 230 * s))
        pen.lineTo((360 * s, 230 * s))
        pen.lineTo((360 * s, 320 * s))
        pen.closePath()
        return pen.glyph()

    # Distinct recognizable geometric silhouette parameterized by glyph index so each letter is unique
    idx = list(GLYPH_SPECS.keys()).index(gname)
    w = (GLYPH_SPECS[gname][1] - 120) * s
    top = (680 - (idx % 3) * 20) * s
    notch = (120 + (idx % 4) * 55) * s
    pen.moveTo((60 * s, 0))
    pen.lineTo((60 * s, top))
    pen.lineTo((60 * s + w, top))
    pen.qCurveTo((60 * s + w + 40 * s, top * 0.5), (60 * s + w - notch * 0.3, notch))
    pen.lineTo((60 * s + w, 0))
    pen.closePath()
    return pen.glyph()


def _draw_test_glyph_cff(gname: str, width: int) -> object:
    """Draw deterministic cubic Bézier CFF CharStrings."""
    pen = T2CharStringPen(width=width, glyphSet=None)
    if gname == "space":
        return pen.getCharString()
    if gname == "O":
        # Outer counter-clockwise cubic oval
        pen.moveTo((370, 0))
        pen.curveTo((540, 0), (640, 140), (640, 350))
        pen.curveTo((640, 560), (540, 700), (370, 700))
        pen.curveTo((200, 700), (100, 560), (100, 350))
        pen.curveTo((100, 140), (200, 0), (370, 0))
        pen.closePath()
        # Inner clockwise counter
        pen.moveTo((370, 110))
        pen.curveTo((260, 110), (220, 200), (220, 350))
        pen.curveTo((220, 500), (260, 590), (370, 590))
        pen.curveTo((480, 590), (520, 500), (520, 350))
        pen.curveTo((520, 200), (480, 110), (370, 110))
        pen.closePath()
        return pen.getCharString()
    if gname == "hyphen":
        pen.moveTo((60, 230))
        pen.lineTo((360, 230))
        pen.lineTo((360, 320))
        pen.lineTo((60, 320))
        pen.closePath()
        return pen.getCharString()

    idx = list(GLYPH_SPECS.keys()).index(gname)
    w = width - 120
    top = 680 - (idx % 3) * 20
    pen.moveTo((60, 0))
    pen.lineTo((60 + w, 0))
    pen.curveTo((60 + w + 35, 180), (60 + w - 25, 480), (60 + w, top))
    pen.lineTo((60, top))
    pen.closePath()
    return pen.getCharString()


def ensure_test_fonts() -> tuple[Path, Path]:
    """Build `TestGeoSans.ttf` (2048 UPM TrueType) and `TestCubicSans.otf` (1000 UPM OpenType CFF)."""
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    ttf_path = FONTS_DIR / "TestGeoSans.ttf"
    otf_path = FONTS_DIR / "TestCubicSans.otf"

    glyph_order = list(GLYPH_SPECS.keys())
    cmap = {cp: name for name, (cp, _) in GLYPH_SPECS.items() if cp > 0}

    # 1. TrueType (2048 UPM)
    upem_tt = 2048
    scale_tt = upem_tt / 1000.0
    fb_tt = FontBuilder(upem_tt, isTTF=True)
    fb_tt.setupGlyphOrder(glyph_order)
    fb_tt.setupCharacterMap(cmap)
    fb_tt.setupGlyf({g: _draw_test_glyph_tt(g, scale_tt) for g in glyph_order})
    fb_tt.setupHorizontalMetrics(
        {g: (int(round(w * scale_tt)), int(round(60 * scale_tt))) for g, (_, w) in GLYPH_SPECS.items()}
    )
    fb_tt.setupHorizontalHeader(ascent=int(800 * scale_tt), descent=int(-200 * scale_tt))
    fb_tt.setupNameTable({"familyName": "TestGeoSans", "styleName": "Regular"})
    fb_tt.setupOS2(sTypoAscender=int(800 * scale_tt), sTypoDescender=int(-200 * scale_tt))
    fb_tt.setupPost()
    fb_tt.save(ttf_path)

    # 2. OpenType CFF (1000 UPM)
    fb_cff = FontBuilder(1000, isTTF=False)
    fb_cff.setupGlyphOrder(glyph_order)
    fb_cff.setupCharacterMap(cmap)
    charstrings = {g: _draw_test_glyph_cff(g, w) for g, (_, w) in GLYPH_SPECS.items()}
    fb_cff.setupCFF(
        psName="TestCubicSans-Regular",
        fontInfo={"FullName": "TestCubicSans Regular", "FamilyName": "TestCubicSans"},
        charStringsDict=charstrings,
        privateDict={"defaultWidthX": 600, "nominalWidthX": 600},
    )
    fb_cff.setupHorizontalMetrics({g: (w, 60) for g, (_, w) in GLYPH_SPECS.items()})
    fb_cff.setupHorizontalHeader(ascent=800, descent=-200)
    fb_cff.setupNameTable({"familyName": "TestCubicSans", "styleName": "Regular"})
    fb_cff.setupOS2(sTypoAscender=800, sTypoDescender=-200)
    fb_cff.setupPost()
    fb_cff.save(otf_path)

    return ttf_path, otf_path


def _make_simple_font_dict(
    pdf: pikepdf.Pdf,
    font_bytes: bytes,
    is_cff_opentype: bool,
    base_font: str,
) -> pikepdf.Dictionary:
    first_char = 32
    last_char = 90
    cp_to_width = {cp: w for _, (cp, w) in GLYPH_SPECS.items() if cp > 0}
    widths = [cp_to_width.get(c, 600) for c in range(first_char, last_char + 1)]

    fd = pikepdf.Dictionary(
        Type=pikepdf.Name("/FontDescriptor"),
        FontName=pikepdf.Name(f"/{base_font}"),
        Flags=32,
        FontBBox=pikepdf.Array([0, -200, 800, 800]),
        ItalicAngle=0,
        Ascent=800,
        Descent=-200,
        CapHeight=700,
        StemV=80,
    )
    if is_cff_opentype:
        ff3 = pdf.make_stream(font_bytes)
        ff3["/Subtype"] = pikepdf.Name("/OpenType")
        fd["/FontFile3"] = pdf.make_indirect(ff3)
        subtype = pikepdf.Name("/Type1")
    else:
        ff2 = pdf.make_stream(font_bytes)
        ff2["/Length1"] = len(font_bytes)
        fd["/FontFile2"] = pdf.make_indirect(ff2)
        subtype = pikepdf.Name("/TrueType")

    fdict = pikepdf.Dictionary(
        Type=pikepdf.Name("/Font"),
        Subtype=subtype,
        BaseFont=pikepdf.Name(f"/{base_font}"),
        FirstChar=first_char,
        LastChar=last_char,
        Widths=pikepdf.Array(widths),
        Encoding=pikepdf.Name("/WinAnsiEncoding"),
        FontDescriptor=pdf.make_indirect(fd),
    )
    return pdf.make_indirect(fdict)


def _make_cid_tt_font_dict(pdf: pikepdf.Pdf, ttf_bytes: bytes, base_font: str) -> pikepdf.Dictionary:
    glyph_order = list(GLYPH_SPECS.keys())
    w_entries: list = []
    for gid, gname in enumerate(glyph_order):
        w_entries.extend([gid, pikepdf.Array([GLYPH_SPECS[gname][1]])])

    ff2 = pdf.make_stream(ttf_bytes)
    ff2["/Length1"] = len(ttf_bytes)
    fd = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/FontDescriptor"),
            FontName=pikepdf.Name(f"/{base_font}"),
            Flags=4,
            FontBBox=pikepdf.Array([0, -200, 800, 800]),
            ItalicAngle=0,
            Ascent=800,
            Descent=-200,
            CapHeight=700,
            StemV=80,
            FontFile2=pdf.make_indirect(ff2),
        )
    )
    cid_font = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/Font"),
            Subtype=pikepdf.Name("/CIDFontType2"),
            BaseFont=pikepdf.Name(f"/{base_font}"),
            CIDSystemInfo=pikepdf.Dictionary(
                Registry=pikepdf.String("Adobe"),
                Ordering=pikepdf.String("Identity"),
                Supplement=0,
            ),
            FontDescriptor=fd,
            DW=600,
            W=pikepdf.Array(w_entries),
            CIDToGIDMap=pikepdf.Name("/Identity"),
        )
    )
    return pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/Font"),
            Subtype=pikepdf.Name("/Type0"),
            BaseFont=pikepdf.Name(f"/{base_font}"),
            Encoding=pikepdf.Name("/Identity-H"),
            DescendantFonts=pikepdf.Array([cid_font]),
        )
    )


def ensure_sample_pdfs() -> tuple[Path, Path, Path]:
    """Generate the 3 canonical Phase 1 test PDFs in `tests/pdf_samples/`."""
    ttf_path, otf_path = ensure_test_fonts()
    ttf_bytes = ttf_path.read_bytes()
    otf_bytes = otf_path.read_bytes()
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    p1 = SAMPLES_DIR / "01_truetype_simple.pdf"
    p2 = SAMPLES_DIR / "02_opentype_cff.pdf"
    p3 = SAMPLES_DIR / "03_cmyk_prepress_vector.pdf"

    # --- Sample 1: Embedded TrueType (2048 UPM), Tj, TJ, Tc, Tw, Tz, Tr 0/1/2 ---
    pdf1 = pikepdf.Pdf.new()
    page1 = pdf1.add_blank_page(page_size=(595.0, 420.0))
    f_tt1 = _make_simple_font_dict(pdf1, ttf_bytes, is_cff_opentype=False, base_font="TestGeoSans")
    page1.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f_tt1))
    stream1 = (
        b"0.95 0.96 0.98 rg 20 20 555 380 re f\n"
        b"BT /F1 36 Tf 1 0 0 1 50 330 Tm 0.1 0.2 0.45 rg (PDF OUTLINER) Tj ET\n"
        b"BT /F1 24 Tf 1 0 0 1 50 270 Tm 1.5 Tc 4 Tw 0.15 0.15 0.15 rg (TEST 123 - A O B) Tj ET\n"
        b"BT /F1 26 Tf 1 0 0 1 50 210 Tm 110 Tz 0.6 0.1 0.1 rg [(T) 60 (EST) -40 (FO) 30 (NT)] TJ ET\n"
        b"1.2 w 0.1 0.35 0.2 RG 0.82 0.94 0.86 rg\n"
        b"BT /F1 40 Tf 1 0 0 1 50 130 Tm 2 Tr (STROKED O A T) Tj ET\n"
    )
    page1.Contents = pdf1.make_stream(stream1)
    pdf1.save(p1)

    # --- Sample 2: Embedded OpenType CFF (1000 UPM) + Type0/CIDFontType2, rotated Tm & TJ ---
    pdf2 = pikepdf.Pdf.new()
    page2 = pdf2.add_blank_page(page_size=(595.0, 420.0))
    f_cff = _make_simple_font_dict(pdf2, otf_bytes, is_cff_opentype=True, base_font="TestCubicSans")
    f_cid = _make_cid_tt_font_dict(pdf2, ttf_bytes, base_font="ABCDEF+TestGeoSansCID")
    page2.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f_cff, C0=f_cid))
    # GIDs in GLYPH_SPECS: look up dynamically by glyph name
    g_order = list(GLYPH_SPECS.keys())
    cid_word = ["P", "D", "F", "space", "C", "I", "D", "hyphen", "one", "two"]
    cid_hex = "".join(f"{g_order.index(gn):04X}" for gn in cid_word).encode("ascii")
    stream2 = (
        b"0.98 0.97 0.94 rg 15 15 565 390 re f\n"
        b"BT /F1 34 Tf 1 0 0 1 50 330 Tm 0.2 0.1 0.35 rg (CFF OPENTYPE 123) Tj ET\n"
        b"BT /F1 26 Tf 0.9659 0.2588 -0.2588 0.9659 60 220 Tm 0.45 0.15 0.05 rg [(O) 40 (T) -30 (F - CFF)] TJ ET\n"
        b"BT /C0 32 Tf 1 0 0 1 50 110 Tm 0.05 0.3 0.4 rg <" + cid_hex + b"> Tj ET\n"
    )
    page2.Contents = pdf2.make_stream(stream2)
    pdf2.save(p2)

    # --- Sample 3: Prepress CMYK + Spot Separation + Overprint + Trim/BleedBox + Form XObject + Tr=4 Clip ---
    pdf3 = pikepdf.Pdf.new()
    page3 = pdf3.add_blank_page(page_size=(595.0, 420.0))
    page3.obj["/TrimBox"] = pikepdf.Array([15.0, 15.0, 580.0, 405.0])
    page3.obj["/BleedBox"] = pikepdf.Array([5.0, 5.0, 590.0, 415.0])

    # PostScript Type 4 tint transform function for Spot Color -> DeviceCMYK (0, 0.95, 1.0, 0)
    tint_fn = pdf3.make_stream(b"{ dup 0.95 mul exch 1.0 mul 0 4 -1 roll 0 4 1 roll }")
    # Use clean 1->4 stack tint transform: tint -> [0, 0.95*t, 1.0*t, 0]
    tint_fn = pdf3.make_stream(b"{ dup 0.95 mul exch 1.0 mul 0 3 1 roll 0 }")
    tint_fn["/FunctionType"] = 4
    tint_fn["/Domain"] = pikepdf.Array([0.0, 1.0])
    tint_fn["/Range"] = pikepdf.Array([0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0])

    spot_cs = pikepdf.Array(
        [
            pikepdf.Name("/Separation"),
            pikepdf.Name("/PANTONE_485_C"),
            pikepdf.Name("/DeviceCMYK"),
            pdf3.make_indirect(tint_fn),
        ]
    )
    gs_op = pdf3.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name("/ExtGState"),
            OP=True,
            op=True,
            OPM=1,
        )
    )
    f_tt3 = _make_simple_font_dict(pdf3, ttf_bytes, is_cff_opentype=False, base_font="TestGeoSans")

    # Nested Form XObject /Fm1
    fm1 = pdf3.make_stream(
        b"q 0.85 0.10 0.0 0.0 k 0 0 260 65 re f "
        b"BT /F1 24 Tf 1 0 0 1 16 22 Tm 0 0 0 1 k (FORM XOBJECT) Tj ET Q"
    )
    fm1["/Type"] = pikepdf.Name("/XObject")
    fm1["/Subtype"] = pikepdf.Name("/Form")
    fm1["/BBox"] = pikepdf.Array([0.0, 0.0, 260.0, 65.0])
    fm1["/Resources"] = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f_tt3))

    page3.Resources = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=f_tt3),
        ColorSpace=pikepdf.Dictionary(CS_SPOT=spot_cs),
        ExtGState=pikepdf.Dictionary(GS_OP=gs_op),
        XObject=pikepdf.Dictionary(Fm1=pdf3.make_indirect(fm1)),
    )

    stream3 = (
        # Vector CMYK background frame & registration bars (must stay untouched!)
        b"0.06 0.03 0.0 0.0 k 20 20 555 380 re f\n"
        b"1 0 0 0 k 40 370 60 12 re f\n"
        b"0 1 0 0 k 105 370 60 12 re f\n"
        b"0 0 1 0 k 170 370 60 12 re f\n"
        b"0 0 0 1 k 235 370 60 12 re f\n"
        # Overprinted CMYK Black headline + Spot Color subhead
        b"q /GS_OP gs\n"
        b"BT /F1 34 Tf 1 0 0 1 40 315 Tm 0 0 0 1 k (CMYK PREPRESS) Tj "
        b"/CS_SPOT cs 1.0 scn 0 -42 Td (SPOT 123 - O A T) Tj ET\n"
        b"Q\n"
        # Tr=7 Clipping text masking diagonal/horizontal CMYK stripes!
        b"q\n"
        b"BT /F1 54 Tf 1 0 0 1 40 180 Tm 7 Tr (OAT - 123) Tj ET\n"
        b"0.0 0.85 1.0 0.0 k 35 175 450 22 re f\n"
        b"0.9 0.0 0.8 0.0 k 35 197 450 25 re f\n"
        b"Q\n"
        # Place nested Form XObject /Fm1
        b"q 1 0 0 1 40 70 cm /Fm1 Do Q\n"
    )
    page3.Contents = pdf3.make_stream(stream3)
    pdf3.save(p3)

    return p1, p2, p3


if __name__ == "__main__":
    s1, s2, s3 = ensure_sample_pdfs()
    print("Generated sample PDFs:", s1, s2, s3)
