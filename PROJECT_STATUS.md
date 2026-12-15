# PROJECT STATUS — PDF Font Outliner

- **Путь проекта**: `C:\_CODE\Utilites\PDF_Outline`
- **Текущая версия кода**: `v0.2.1` (лицензионно чистый стек без AGPL/GPL, английский CLI и отчёт)
- **Готовый релизный EXE**: `dist\PDF_Font_Outliner.exe` (`v0.2.1`, 38.42 МБ, `pypdfium2` Apache-2.0, EN вывод + EN `PDF_Outline_Report.txt`, авто-очистка осиротевших `/Font` ресурсов, устойчивость к усечённым `cmap` Format 0)
- **Рабочая резервная копия v0.1.0 (RU)**: `dist\PDF_Font_Outliner_v0.1.0_RU_backup.exe` (94.41 МБ, сохранена нетронутой)
- **Стек (100% Permissive / Weak Copyleft)**: Python 3.12.10 (`.venv`), `pikepdf 10.18.4` (MPL-2.0) + `libqpdf 12.4.2` (Apache-2.0), `fontTools 4.69.1` (MIT), `pypdfium2 5.15.2` (Apache-2.0 / BSD-3-Clause), `Pillow 13.0` (MIT-CMU), `NumPy 2.5.5` (BSD-3-Clause), `pytest 9.2.0` (MIT).

---

## 1. Статус этапов

- **Phase 1 (Proof of Concept)** — ЗАВЕРШЁН.
- **Phase 2 (Углублённый Core Engine)** — ЗАВЕРШЁН:
  - Все 8 режимов `Tr (0..7)`, `Tj`/`TJ`/`'`/`"`, горизонтальный и вертикальный (`WMode=1`) режимы, `TrueType`, `OpenType CFF/CFF2`, `Type1C`, `CIDFontType0C`, `Type 1`, `Type 0/CIDFont`.
  - Векторизация монохромных векторных шрифтов `Type 3` (`CharProcs` с `m`/`l`/`c`/`v`/`y`/`re`/`cm`) + безопасная диагностика растровых/цветных `Type 3`.
  - Поддержка вариативных шрифтов (`fvar` / `CFF2` / `gvar`), массивной формы `CMap` (`bfrange [...]`) и опциональной безопасной очистки неиспользуемых `/Font` ресурсов (`--prune-fonts`).
- **Phase 3 (Лицензионно чистая Validation)** — ЗАВЕРШЁН:
  - `PyMuPDF` (AGPL-3.0) полностью удалён и заменён на `pypdfium2` (Apache-2.0 / BSD-3-Clause).
  - Независимая проверка `PDFium TextPage` (`0` извлекаемых символов) + попиксельная и `16×16` блочная сверка на 300 DPI + опциональный внешний адаптер `Poppler (pdffonts)`.
  - Добавлена лицензия `LICENSE` (MIT) и обновлён `LICENSES.md` (**0 GPL / 0 AGPL**).

---

## 2. План следующих шагов (GitHub Publication & Localization)

1. **Английская локализация (`EN` CLI + `EN` краткий отчёт + `README.md` EN/RU)** *(запланировано следующим шагом по запросу пользователя)*.
2. **Пересборка лицензионно чистого `PDF_Font_Outliner.exe` (`v0.2.0`)** на базе `pypdfium2` (ожидаемый размер ~30–35 МБ вместо 94 МБ, 0 AGPL/GPL внутри).
3. **Инициализация Git-репозитория и публикация на GitHub** (`MIT License`, GitHub Releases с автономным `.exe`).
4. **Phase 4 (опционально)**: минималистичный GUI на `PySide6` (LGPL-3.0, динамические DLL `--onedir`).

---

## 3. Development Log

- **2026-12-15 (v0.2.0)**: Полный переход валидации и рендеринга на лицензионно чистый `pypdfium2` (удалён AGPL `PyMuPDF`), добавлены `LICENSE` (MIT), векторизация чисто векторных `Type 3`, поддержка `fvar`/`bfrange [...]`, опция `--prune-fonts`, `PDFium TextPage` кросс-проверка и внешний адаптер `Poppler (pdffonts)`.
- **2026-12-15 (v0.1.0)**: Реализация модульного ядра Phase 1, 11-пунктового валидатора, 3 эталонных PDF, верификация на боевом PDF/X макете из `test_PDF` и сборка рабочей автономной версии `dist\PDF_Font_Outliner.exe`.
