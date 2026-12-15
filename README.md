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

### Quick Start — Standalone Windows `.exe` & macOS Binaries

**Windows x64:**
1. Place `PDF_Font_Outliner.exe` into any folder containing PDF files.
2. Double-click `PDF_Font_Outliner.exe`.
3. Every `*.pdf` in that folder (excluding `*_outlined.pdf`) is converted to `<name>_outlined.pdf` and validated at 300 DPI.
4. A single concise summary report `PDF_Outline_Report.txt` is written in the same folder.

**macOS (Apple Silicon `arm64` & Intel `x86_64`):**
1. Download `PDF_Font_Outliner_macOS_arm64.zip` (M1–M4) or `PDF_Font_Outliner_macOS_x86_64.zip` (Intel) from [GitHub Releases](https://github.com/SaidAuita/PDF-Font-Outliner/releases) and unzip into any folder with PDFs.
2. Double-click `Run_PDF_Font_Outliner.command` (on first launch, right-click → **Open**, or run `xattr -dr com.apple.quarantine .` in Terminal).

![Before and After on macOS — Adobe Illustrator 2026 CMYK Preview](img/before_after_mac.png)
*macOS (Adobe Illustrator 2026, CMYK Preview): Left — missing system fonts; Right — outlined by `PDF_Font_Outliner` on macOS.*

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

## 🛠️ Other Projects

**[Layer Compare](https://github.com/SaidAuita/Layer-Compare)**
* Free UXP plugin for Adobe Photoshop 2027 to compare any two layers or nested groups using Photoshop's native GPU Quick Compare split view in 1 click.

**[AI Dimension](https://github.com/SaidAuita/AI-Dimension)**
* Modern CEP extension panel for Adobe Illustrator to automatically draw technical dimensions, bounds, gaps, and radius/diameter callouts.

**[ID Dimension](https://github.com/SaidAuita/ID-Dimension)**
* A similar dimensioning tool designed specifically for Adobe InDesign (includes both CEP panel and standalone `.jsx` ScriptUI palette).

**[ComfyUI Photoshop Plugin (PH-CU-S)](https://github.com/SaidAuita/ComfyUI_PH-CU-S)**
* A powerful Photoshop UXP plugin powered by ComfyUI, providing direct bidirectional integration with local generative AI models (including built-in Quick Compare, Prompt Library, Inpaint/Outpaint, and workflows) with zero cloud fees.

### 💎 QR Code with Custom Shape Logo

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://ph-cu-s.com/ai-code-pro">
        <img src="img/ai_code_pro.png" width="130" alt="AI Code PRO - Custom Shape Logo QR Code" /><br/>
        <b>AI Code PRO</b>
      </a><br/>
      <sub>Vector Barcodes (18 Standards) & Designer QR Codes for <b>Adobe Illustrator</b></sub><br/><br/>
      <a href="https://ph-cu-s.com/ai-code-pro"><img src="https://img.shields.io/badge/PRO-Illustrator%20Extension-orange.svg" alt="AI Code PRO" /></a>
    </td>
    <td align="center" width="50%">
      <a href="https://ph-cu-s.com/id-code-pro">
        <img src="img/id_code_pro.png" width="130" alt="ID Code PRO - Custom Shape Logo QR Code" /><br/>
        <b>ID Code PRO</b>
      </a><br/>
      <sub>Vector Barcodes (18 Standards) & Designer QR Codes for <b>Adobe InDesign</b></sub><br/><br/>
      <a href="https://ph-cu-s.com/id-code-pro"><img src="https://img.shields.io/badge/PRO-InDesign%20Extension-purple.svg" alt="ID Code PRO" /></a>
    </td>
  </tr>
</table>

---

## Русская версия

Локальный инструмент допечатной подготовки (Prepress) для Windows, переводящий текстовые объекты PDF напрямую в точные векторные кривые Безье на уровне Content Streams — без растеризации, без пересборки документа и без Adobe Acrobat, PitStop или Ghostscript.

### Основные возможности (RU)

- **Неразрушающая модификация Content Streams (`pikepdf` + `libqpdf`)**: изменяются только потоки с текстовыми блоками `BT..ET` (страницы, вложенные `Form XObjects`, `Appearance Streams`). Оригиналы никогда не перезаписываются.
- **Полная сохранность допечатных параметров**: `DeviceCMYK`, `Separation` / `DeviceN` (Spot-цвета), `OutputIntents` (ICC-профили PDF/X), `Overprint` (`/OP`, `/op`, `/OPM`), прозрачности, `Soft Masks`, боксы геометрии и растровые изображения (побайтовая сверка SHA-256).
- **Точные контуры (`fontTools`)**: `TrueType`, `OpenType CFF/CFF2`, `Type1C`, `Type 1`, `Type 0/CIDFont` и векторные `Type 3`; аналитический перевод квадратичных кривых в кубические с нулевой погрешностью; все 8 режимов `Tr (0..7)`, включая обтравочные маски `W n`.
- **Лицензионно чистая валидация (`pypdfium2` — Apache-2.0)**: проверка синтаксиса, отсутствия шрифтов и извлекаемого текста, попиксельная и блочная (`16×16 px`) сверка на 300 DPI. В проекте **0 GPL / 0 AGPL** зависимостей ([LICENSES.md](LICENSES.md)).

### Быстрый запуск автономных сборок (Windows и macOS)

**Windows x64:**
1. Скопируйте `PDF_Font_Outliner.exe` в папку с PDF-файлами и запустите двойным кликом.
2. Рядом с каждым оригиналом появится `<имя>_outlined.pdf` (оригиналы не изменяются, файлы `*_outlined.pdf` при повторном запуске пропускаются).
3. В той же папке создаётся единый краткий отчёт `PDF_Outline_Report.txt` по всем обработанным файлам.

**macOS (Apple Silicon `arm64` и Intel `x86_64`):**
1. Скачайте `PDF_Font_Outliner_macOS_arm64.zip` (M1–M4) или `PDF_Font_Outliner_macOS_x86_64.zip` (Intel) из [GitHub Releases](https://github.com/SaidAuita/PDF-Font-Outliner/releases) и распакуйте в папку с PDF.
2. Запустите `Run_PDF_Font_Outliner.command` двойным кликом (при первом запуске: ПКМ → **Открыть**, либо `xattr -dr com.apple.quarantine .` в Терминале).

![До и После на macOS — Adobe Illustrator 2026 (CMYK)](img/before_after_mac.png)
*macOS (Adobe Illustrator 2026, CMYK Preview): слева — отсутствующие шрифты, справа — результат работы `PDF_Font_Outliner` на macOS.*

---

## 🛠️ Мои проекты

**[Layer Compare](https://github.com/SaidAuita/Layer-Compare)**
* Бесплатный UXP-плагин для Adobe Photoshop 2027, позволяющий в 1 клик сравнить любые два слоя или вложенные группы через нативную GPU-шторку Quick Compare.

**[AI Dimension](https://github.com/SaidAuita/AI-Dimension)**
* Современная CEP-панель для Adobe Illustrator для автоматического проставления технических размеров, габаритов, зазоров, радиусов и диаметров.

**[ID Dimension](https://github.com/SaidAuita/ID-Dimension)**
* Аналогичный инструмент для Adobe InDesign (включает как панель CEP, так и скрипт ScriptUI).

**[ComfyUI Photoshop Plugin (PH-CU-S)](https://github.com/SaidAuita/ComfyUI_PH-CU-S)**
* Мощный плагин для Photoshop на базе ComfyUI, обеспечивающий прямую интеграцию с локальными генеративными моделями (включает встроенный Quick Compare, библиотеку промптов, Inpaint/Outpaint и готовые workflow) без облачных подписок.

### 💎 QR код с логотипом произвольной формы

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://ph-cu-s.com/ru/ai-code-pro">
        <img src="img/ai_code_pro_ru.png" width="130" alt="AI Code PRO - QR код с логотипом произвольной формы" /><br/>
        <b>AI Code PRO</b>
      </a><br/>
      <sub>Генератор векторных штрихкодов (18 стандартов) и дизайнерских QR-кодов для <b>Adobe Illustrator</b></sub><br/><br/>
      <a href="https://ph-cu-s.com/ru/ai-code-pro"><img src="https://img.shields.io/badge/PRO-Расширение%20Illustrator-orange.svg" alt="AI Code PRO" /></a>
    </td>
    <td align="center" width="50%">
      <a href="https://ph-cu-s.com/ru/id-code-pro">
        <img src="img/id_code_pro_ru.png" width="130" alt="ID Code PRO - QR код с логотипом произвольной формы" /><br/>
        <b>ID Code PRO</b>
      </a><br/>
      <sub>Генератор векторных штрихкодов (18 стандартов) и дизайнерских QR-кодов для <b>Adobe InDesign</b></sub><br/><br/>
      <a href="https://ph-cu-s.com/ru/id-code-pro"><img src="https://img.shields.io/badge/PRO-Расширение%20InDesign-purple.svg" alt="ID Code PRO" /></a>
    </td>
  </tr>
</table>
