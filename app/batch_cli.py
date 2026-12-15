"""Standalone batch runner for PDF_Font_Outliner.exe (English CLI & Summary Report).

Processes all PDF files located in the same directory as the executable,
writes `<name>_outlined.pdf` without overwriting originals, and creates
a single concise summary report `PDF_Outline_Report.txt` for all files.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from app import __version__
from app.core.pdf_rewriter import RewriteOptions, convert_pdf_to_outlines
from app.core.pdf_validator import validate_conversion
from app.utils.file_utils import build_output_path


def _resolve_work_dir(explicit_dir: str | None) -> Path:
    if explicit_dir:
        return Path(explicit_dir).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd().resolve()


def _find_pdfs(folder: Path) -> list[Path]:
    pdfs: list[Path] = []
    for child in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_file():
            continue
        if child.suffix.lower() != ".pdf":
            continue
        if child.stem.lower().endswith("_outlined"):
            continue
        pdfs.append(child)
    return pdfs


def run_batch(
    work_dir: Path,
    dpi: int = 300,
    no_visual: bool = False,
    prune_fonts: bool = True,
) -> tuple[int, Path]:
    """Convert all PDFs in `work_dir` and write a single concise English report `PDF_Outline_Report.txt`."""
    started_at = datetime.now()
    t0 = time.perf_counter()

    pdfs = _find_pdfs(work_dir)
    report_path = work_dir / "PDF_Outline_Report.txt"

    lines: list[str] = [
        f"PDF Font Outliner v{__version__} — Batch Processing Summary Report",
        f"Date:   {started_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Folder: {work_dir}",
        "=" * 78,
    ]

    if not pdfs:
        msg = "No PDF files found to process (files ending with *_outlined.pdf are skipped)."
        print(msg)
        lines.append(msg)
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 0, report_path

    print(f"PDF Font Outliner v{__version__}")
    print(f"Folder: {work_dir}")
    print(f"PDF files found: {len(pdfs)}\n")

    opts = RewriteOptions(
        process_form_xobjects=True,
        process_appearance_streams=True,
        remove_unused_resources=prune_fonts,
    )

    counts = {"SUCCESS": 0, "WARNING": 0, "FAILED": 0}
    file_entries: list[str] = []

    for idx, pdf_path in enumerate(pdfs, start=1):
        print(f"[{idx}/{len(pdfs)}] Processing: {pdf_path.name} ...", flush=True)
        ft0 = time.perf_counter()
        try:
            out_pdf = build_output_path(pdf_path, output_dir=work_dir)
            summary = convert_pdf_to_outlines(pdf_path, out_pdf, options=opts)
            val = validate_conversion(
                original_pdf=pdf_path,
                outlined_pdf=out_pdf,
                rewrite_summary=summary,
                run_visual_comparison=not no_visual,
                visual_dpi=dpi,
            )
            dt = time.perf_counter() - ft0
            status = val.status
            counts[status] = counts.get(status, 0) + 1

            rd = val.report_dict
            vis_str = rd.get("visual_validation", "skipped")
            vis_metrics = rd.get("visual_metrics") or {}
            mae_part = (
                f" (MAE={vis_metrics['max_mean_abs_diff']:.3f})"
                if "max_mean_abs_diff" in vis_metrics
                else ""
            )

            prepress_ok = (
                rd.get("color_spaces_preserved")
                and rd.get("output_intent_preserved")
                and rd.get("spot_colors_preserved")
                and rd.get("overprint_preserved")
                and rd.get("transparency_preserved")
                and rd.get("images_untouched")
            )

            console_line = (
                f"    -> {status} | {out_pdf.name} | "
                f"Fonts: {rd.get('fonts_found', 0)}->{rd.get('fonts_remaining', 0)} | "
                f"Text: {rd.get('text_objects_converted', 0)}/{rd.get('text_objects_found', 0)} "
                f"({rd.get('glyphs_outlined', 0)} glyphs) | "
                f"Visual: {vis_str}{mae_part} | {dt:.2f}s"
            )
            print(console_line, flush=True)

            block = [
                f"{idx}. {pdf_path.name}  ->  {out_pdf.name}",
                f"   Status: {status} ({dt:.2f}s)",
                (
                    f"   Pages: {rd.get('pages', 0)} | "
                    f"Fonts: {rd.get('fonts_found', 0)} -> {rd.get('fonts_remaining', 0)} | "
                    f"Text Objects: {rd.get('text_objects_converted', 0)}/{rd.get('text_objects_found', 0)} "
                    f"(Glyphs: {rd.get('glyphs_outlined', 0)})"
                ),
                (
                    f"   Vector Ops: {rd.get('vector_ops_before', 0)} -> {rd.get('vector_ops_after', 0)} | "
                    f"Prepress (CMYK/ICC/Spot/OP/Img): {'OK' if prepress_ok else 'ISSUE'} | "
                    f"Visual {dpi} DPI: {vis_str}{mae_part}"
                ),
            ]
            for warn in rd.get("warnings", []):
                block.append(f"   [WARNING] {warn}")
            for err in rd.get("errors", []):
                block.append(f"   [ERROR]   {err}")
            file_entries.append("\n".join(block))

        except Exception as exc:
            dt = time.perf_counter() - ft0
            counts["FAILED"] += 1
            print(f"    -> FAILED | Error: {exc} ({dt:.2f}s)", flush=True)
            file_entries.append(
                f"{idx}. {pdf_path.name}\n"
                f"   Status: FAILED ({dt:.2f}s)\n"
                f"   [ERROR]   {exc}"
            )

    total_dt = time.perf_counter() - t0
    summary_header = (
        f"Total Files: {len(pdfs)} | "
        f"SUCCESS: {counts['SUCCESS']} | "
        f"WARNING: {counts['WARNING']} | "
        f"FAILED: {counts['FAILED']} | "
        f"Elapsed: {total_dt:.2f}s"
    )
    lines.append(summary_header)
    lines.append("=" * 78)
    lines.append("")
    lines.append("\n\n".join(file_entries))
    lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")

    print("\n" + "=" * 78)
    print(summary_header)
    print(f"Report saved: {report_path}")
    print("=" * 78)

    exit_code = 1 if counts["FAILED"] > 0 else 0
    return exit_code, report_path


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="PDF_Font_Outliner",
        description="Convert all PDFs in the executable's folder to vector outlines and write a summary report.",
    )
    parser.add_argument(
        "--dir",
        dest="work_dir",
        default=None,
        help="Target folder containing PDF files (default: folder containing the executable)",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="DPI for pixel-by-pixel visual validation (default: 300)",
    )
    parser.add_argument(
        "--no-visual",
        action="store_true",
        help="Skip visual rendering comparison",
    )
    parser.add_argument(
        "--keep-font-resources",
        action="store_true",
        help="Retain orphaned /Font entries in /Resources dictionaries after full conversion",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Exit immediately without waiting for Enter",
    )
    args = parser.parse_args(argv)

    work_dir = _resolve_work_dir(args.work_dir)
    exit_code, _ = run_batch(
        work_dir=work_dir,
        dpi=args.dpi,
        no_visual=args.no_visual,
        prune_fonts=not args.keep_font_resources,
    )

    if getattr(sys, "frozen", False) and not args.no_pause and sys.stdin and sys.stdin.isatty():
        try:
            input("\nPress Enter to exit...")
        except EOFError:
            pass

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
