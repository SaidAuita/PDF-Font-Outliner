# Changelog — PDF Font Outliner

Все значимые изменения проекта фиксируются в данном файле.

---

## [0.2.1] — 2026-12-15 (Bugfix: Malformed Subset `cmap` Subtables)

### Исправлено
- **Устойчивость к битым/усечённым подтаблицам `cmap` в subset-шрифтах (`font_extractor.py`, `font_mapper.py`)**: `TTFont` теперь загружается в режиме `lazy=True`, а каждая подтаблица `cmap` читается изолированно. Усечённая устаревшая подтаблица `Format 0` (MacRoman `(1, 0)`) больше не роняет обработку, если в шрифте присутствует рабочая Windows Unicode-подтаблица `(3, 1)` (воспроизведено и проверено на `JakobCTT-Regular`).
- Подавлены лишние консольные предупреждения `fontTools` о низких метках времени `created`/`modified` в таблице `head` subset-шрифтов.

---

## [0.2.0] — 2026-12-15 (Phase 2–3 License-Clean Engine & Validation)

### Изменено (Лицензионная чистота для GitHub — 0 GPL / 0 AGPL)
- **Полный отказ от `PyMuPDF` (AGPL-3.0)**: модуль визуального сравнения (`app/diagnostics/comparison.py`) и структурно-текстовый валидатор (`app/core/pdf_validator.py`) переведены на **`pypdfium2`** (PDFium — **Apache-2.0 / BSD-3-Clause**).
- Добавлен файл `LICENSE` (**MIT License**) и обновлён `LICENSES.md`.

### Добавлено (Phase 2 Core & Phase 3 Validation)
- **Векторизация чисто векторных шрифтов `Type 3`** (`app/core/font_extractor.py`): монохромные векторные `CharProcs` (`m`, `l`, `c`, `v`, `y`, `re`, `h`, `q`/`Q`/`cm`) переводятся напрямую в кривые через `FontMatrix`; растровые/цветные `Type 3` по-прежнему безопасно отклоняются с `Type3DiagnosticInfo`.
- **Поддержка вариативных шрифтов (`fvar` / `CFF2` / `gvar`)**: явное получение `GlyphSet` по умолчанию (`location={}`).
- **Расширенный парсер `CMap`** (`app/core/font_mapper.py`): добавлена поддержка массивной формы `beginbfrange`/`begincidrange` (`<lo> <hi> [<v1> <v2> ...]`).
- **Опциональная безопасная очистка осиротевших `/Font` ресурсов** (`--prune-fonts` / `RewriteOptions.remove_unused_resources=True`): удаляет неиспользуемые словари `/Font` из `/Resources` только при `0` необработанных текстовых объектов.
- **Независимая кросс-проверка `PDFium TextPage`** в `pdf_validator.py` и опциональный адаптер системного `Poppler (pdffonts)` (`app/diagnostics/poppler_check.py`) без включения GPL-бинарников.

---

## [0.1.0] — 2026-12-15 (Phase 1 Proof of Concept + Core Foundations)

### Добавлено
- **Архитектура проекта**: модульная структура `app/core/`, `app/diagnostics/`, `app/utils/`, `tests/`, `config/`, `LICENSES.md`, `run.bat`.
- **Preflight-анализатор (`app/core/pdf_analyzer.py`, `pdf_parser.py`)**:
  - Рекурсивный обход страниц, вложенных `Form XObjects` и `Appearance Streams` с защитой от циклов по `objgen`.
  - Определение всех типов шрифтов, subset-префиксов, встроенности, цветовых пространств (`DeviceCMYK`, `DeviceRGB`, `DeviceGray`, `ICCBased`, `Separation`, `DeviceN`), Spot-цветов, `OutputIntents`, `Overprint`, `Transparency Groups`, `Soft Masks`, шифрования и ЭЦП.
- **Извлечение и маппинг шрифтов (`font_extractor.py`, `font_mapper.py`)**:
  - Поддержка встроенных `TrueType` (`/FontFile2`), `OpenType CFF` и `CFF2` (`/FontFile3 /OpenType`), автономных потоков `CFF` (`/Type1C`, `/CIDFontType0C`), `Type 1` (`/FontFile` PFB/raw eexec) и композитных `Type 0 / CIDFont` (`CIDFontType0`, `CIDFontType2`).
  - Диагностический инспектор шрифтов `Type 3` и строгий запрет подмены отсутствующих шрифтов системными.
  - Разбор кодировок `WinAnsiEncoding`, `MacRomanEncoding`, `StandardEncoding`, `/Differences`, таблиц `cmap`, `/Identity-H`, `/Identity-V`, пользовательских потоков `CMap` и `/CIDToGIDMap`, а также метрик `/Widths`, `/DW`, `/W`, `/DW2`, `/W2`.
- **Геометрия, контуры и перезапись потоков (`glyph_outliner.py`, `glyph_positioner.py`, `path_generator.py`, `content_stream.py`, `pdf_rewriter.py`)**:
  - Точное аналитическое повышение степени квадратичных кривых TrueType до кубических кривых Безье PDF без погрешности аппроксимации.
  - Полное отслеживание матриц `CTM`, `Tm`, `Tlm` и операторов `BT`, `ET`, `Tf`, `Tm`, `Td`, `TD`, `T*`, `Tc`, `Tw`, `Tz`, `TL`, `Ts`, `Tr`, `Tj`, `TJ`, `'`, `"`.
  - Поддержка всех 8 режимов `Tr` (`0..7`), включая обтравочные контуры `W n` для `Tr = 4..7`.
  - Транзакционная замена блоков `BT..ET` без перекодирования изображений (`recompress_flate=False`) и без изменения ICC-профилей.
- **11-пунктовая валидация и визуальная сверка (`pdf_validator.py`, `diagnostics/*`)**:
  - Проверка синтаксиса через `libqpdf` (`check_pdf_syntax`) и `PyMuPDF`, сверка SHA-256 хешей растровых изображений и ICC-профилей `OutputIntent`, рендеринг 300 DPI с попиксельной и блочной (`16x16 px`) метрикой расхождений, генерация JSON и HTML-отчётов.
- **Тестовый стенд (`tests/`)**:
  - Генератор тестовых шрифтов (`TestGeoSans.ttf` 2048 UPM, `TestCubicSans.otf` 1000 UPM) и 3 эталонных PDF (`01_truetype_simple.pdf`, `02_opentype_cff.pdf`, `03_cmyk_prepress_vector.pdf`).
  - 19 модульных и сквозных `pytest`-тестов, включая проверку реального полиграфического PDF/X макета из `test_PDF`.
