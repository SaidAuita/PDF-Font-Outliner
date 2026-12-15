# PDF Font Outliner

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![License Clean](https://img.shields.io/badge/Dependencies-0%20GPL%20%2F%200%20AGPL-brightgreen.svg)](LICENSES.md)

**Local, offline prepress utility for Windows that converts PDF text objects directly into exact vector Bezier outlines at the PDF Content Stream level — without rasterization, without document reconstruction, and without Adobe Acrobat, PitStop, or Ghostscript.**

![Before and After in Adobe Illustrator (CMYK Preview)](img/before_after.png)
*Left: Opening a PDF in Adobe Illustrator with missing system fonts (pink highlights & broken font substitution). Right: The exact same PDF after PDF Font Outliner — original script & calligraphy glyphs preserved as crisp CMYK vector outlines with zero font dependencies.*

[Русская версия ниже / Russian documentation below](#русская-версия)

---

## Key Features (EN)

- **Surgical Content Stream Rewriting (`pikepdf` + `libqpdf`)**: Modifies only content streams containing text blocks (`BT..ET`) across pages, nested `Form XObjects`, and `Appearance Streams` (with cycle detection). Original PDFs are never overwritten.
- **Full Prepress Preservation**:
  - Preserves `DeviceCMYK`, `DeviceRGB`, `DeviceGray`, `ICCBased`, `Separation`, `DeviceN`, and Spot Colors without color conversion.
  - Preserves `OutputIntents` (PDF/X ICC profiles verified via SHA-256), `Overprint` (`/OP`, `/op`, `/OPM`), Transparency Groups, Soft Masks, Blend Modes, and all page boxes (`MediaBox`, `CropBox`, `BleedBox`, `TrimBox`, `ArtBox`, `UserUnit`, `Rotate`).
  - Preserves embedded raster images byte-for-byte without re-encoding (verified via SHA-256).
- **Exact Outline Geometry (`fontTools`)**:
  - Supports embedded `TrueType` (`/FontFile2`), `OpenType CFF` / `CFF2` (`/FontFile3 /OpenType`), standalone `CFF` (`/Type1C`, `/CIDFontType0C`), `Type 1` (`/FontFile`), `Type 0 / CIDFont` (`CIDFontType0`, `CIDFontType2`, `/Identity-H`, `/Identity-V`, custom embedded `CMap`, `/CIDToGIDMap`), and monochrome vector `Type 3` fonts.
  - Analytical quadratic-to-cubic Bezier degree elevation ($C_1 = \frac{1}{3}P_0 + \frac{2}{3}Q_1$, $C_2 = \frac{1}{3}P_2 + \frac{2}{3}Q_1$) with **zero approximation error**.
  - Full support for all **8 PDF Text Rendering Modes (`Tr 0..7`)**, including invisible text (`Tr=3`) and text clipping masks (`Tr=4..7` emitting `W n` at `ET`).
- **11-Point Structural & Visual Validation (`pypdfium2` — Apache-2.0)**:
  - Verifies syntax (`libqpdf`), page geometry, zero remaining text operators, independent `PDFium TextPage` text extraction (`0` chars), SHA-256 image/ICC preservation, and 300 DPI pixel-by-pixel + `16x16 px` tile visual comparison.
- **100% License-Clean Stack (0 GPL / 0 AGPL)**: Built exclusively on MIT, Apache-2.0, BSD-3-Clause, and MPL-2.0 components (see [LICENSES.md](LICENSES.md)).

### Quick Start — Standalone Windows `.exe`

1. Place `PDF_Font_Outliner.exe` into any folder containing PDF files.
2. Double-click `PDF_Font_Outliner.exe`.
3. Every `*.pdf` in that folder (excluding `*_outlined.pdf`) is converted to `<name>_outlined.pdf` and validated at 300 DPI.
4. A single concise summary report `PDF_Outline_Report.txt` is written in the same folder.

Optional CLI flags for `PDF_Font_Outliner.exe`:
- `--dir "C:\path\to\folder"` — process a specific folder
- `--no-visual` — skip 300 DPI pixel validation for faster batch runs
- `--dpi 150` — change visual validation DPI (default: `300`)
- `--keep-font-resources` — retain orphaned `/Font` entries in `/Resources`
- `--no-pause` — exit immediately without waiting for `Enter`

### Running from Python Source (CLI)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Preflight inspection
.\run.bat preflight "tests\pdf_samples\03_cmyk_prepress_vector.pdf"

# Convert with full JSON & HTML reports
.\run.bat convert "tests\pdf_samples" --prune-fonts

# Run test suite (21 unit & integration tests)
.\.venv\Scripts\python.exe -m pytest -v

# Build standalone Windows EXE
.\.venv\Scripts\python.exe build_exe.py
```

---

## Русская версия

Локальный инструмент допечатной подготовки (Prepress) для Windows, переводящий текстовые объекты PDF напрямую в точные векторные кривые Безье на уровне Content Streams — без растеризации, без пересборки документа и без Adobe Acrobat, PitStop или Ghostscript.

### Основные возможности (RU)

- **Неразрушающая модификация Content Streams (`pikepdf` + `libqpdf`)**: изменяются только потоки с текстовыми блоками `BT..ET` (страницы, вложенные `Form XObjects`, `Appearance Streams`). Оригиналы никогда не перезаписываются.
- **Полная сохранность допечатных параметров**: `DeviceCMYK`, `Separation` / `DeviceN` (Spot-цвета), `OutputIntents` (ICC-профили PDF/X), `Overprint` (`/OP`, `/op`, `/OPM`), прозрачности, `Soft Masks`, боксы геометрии и растровые изображения (побайтовая сверка SHA-256).
- **Точные контуры (`fontTools`)**: `TrueType`, `OpenType CFF/CFF2`, `Type1C`, `Type 1`, `Type 0/CIDFont` и векторные `Type 3`; аналитический перевод квадратичных кривых в кубические с нулевой погрешностью; все 8 режимов `Tr (0..7)`, включая обтравочные маски `W n`.
- **Лицензионно чистая валидация (`pypdfium2` — Apache-2.0)**: проверка синтаксиса, отсутствия шрифтов и извлекаемого текста, попиксельная и блочная (`16×16 px`) сверка на 300 DPI. В проекте **0 GPL / 0 AGPL** зависимостей ([LICENSES.md](LICENSES.md)).

### Быстрый запуск автономного `.exe`

1. Скопируйте `PDF_Font_Outliner.exe` в папку с PDF-файлами и запустите двойным кликом.
2. Рядом с каждым оригиналом появится `<имя>_outlined.pdf` (оригиналы не изменяются, файлы `*_outlined.pdf` при повторном запуске пропускаются).
3. В той же папке создаётся единый краткий отчёт `PDF_Outline_Report.txt` по всем обработанным файлам.
