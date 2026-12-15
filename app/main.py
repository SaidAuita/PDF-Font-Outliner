"""CLI Entrypoint for PDF Font Outliner (Phase 1 Console Engine & Validator)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app import __version__
from app.core.pdf_analyzer import analyze_pdf
from app.core.pdf_rewriter import RewriteOptions, convert_pdf_to_outlines
from app.core.pdf_validator import validate_conversion
from app.diagnostics.structure_report import write_html_report, write_json_report
from app.utils.file_utils import build_output_path, build_report_paths
from app.utils.logging import setup_logging


def _collect_input_pdfs(paths: list[str]) -> list[Path]:
    collected: list[Path] = []
    for raw in paths:
        p = Path(raw).resolve()
        if p.is_dir():
            for child in sorted(p.glob("*.pdf")):
                if not child.stem.endswith("_outlined"):
                    collected.append(child)
        elif p.is_file() and p.suffix.lower() == ".pdf":
            collected.append(p)
        else:
            raise FileNotFoundError(f"Input PDF or directory not found: {p}")
    return collected


def cmd_preflight(args: argparse.Namespace) -> int:
    logger = setup_logging()
    pdfs = _collect_input_pdfs(args.inputs)
    for pdf_path in pdfs:
        logger.info("Running Preflight on: %s", pdf_path)
        rep = analyze_pdf(pdf_path)
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    logger = setup_logging()
    pdfs = _collect_input_pdfs(args.inputs)
    out_dir = Path(args.output_dir).resolve() if args.output_dir else None
    diff_dir = Path(args.diff_dir).resolve() if args.diff_dir else None

    opts = RewriteOptions(
        process_form_xobjects=not args.no_forms,
        process_appearance_streams=not args.no_appearances,
        remove_unused_resources=args.prune_fonts,
    )

    exit_code = 0
    for pdf_path in pdfs:
        out_pdf = build_output_path(
            input_pdf=pdf_path,
            output_dir=out_dir,
            use_outlined_subfolder=args.subfolder,
        )
        logger.info("Converting: %s -> %s", pdf_path.name, out_pdf)

        rewrite_summary = convert_pdf_to_outlines(pdf_path, out_pdf, options=opts)
        val = validate_conversion(
            original_pdf=pdf_path,
            outlined_pdf=out_pdf,
            rewrite_summary=rewrite_summary,
            run_visual_comparison=not args.no_visual,
            visual_dpi=args.dpi,
            save_diff_dir=diff_dir,
        )

        json_rep_path, html_rep_path = build_report_paths(out_pdf)
        write_json_report(val.report_dict, json_rep_path)
        write_html_report(val.report_dict, html_rep_path)

        logger.info(
            "Status: %s | Text objects: %d/%d converted | Active fonts remaining: %d | Visual: %s",
            val.status,
            rewrite_summary.text_objects_converted,
            rewrite_summary.text_objects_found,
            val.fonts_remaining,
            val.visual_validation,
        )
        print(json.dumps(val.report_dict, ensure_ascii=False, indent=2))

        if val.status == "FAILED":
            exit_code = 1

    return exit_code


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf_outliner",
        description=f"PDF Font Outliner v{__version__} — Prepress Text-to-Curve Converter (CLI)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pre = sub.add_parser("preflight", help="Inspect PDF fonts, color spaces, boxes, and prepress attributes")
    p_pre.add_argument("inputs", nargs="+", help="Input PDF file(s) or folder(s)")
    p_pre.set_defaults(func=cmd_preflight)

    p_conv = sub.add_parser("convert", help="Convert PDF text objects to exact vector outlines and validate")
    p_conv.add_argument("inputs", nargs="+", help="Input PDF file(s) or folder(s)")
    p_conv.add_argument("-o", "--output-dir", default=None, help="Optional output directory")
    p_conv.add_argument("--subfolder", action="store_true", help="Save inside an 'Outlined' subfolder")
    p_conv.add_argument("--dpi", type=int, default=300, help="DPI for pixel visual validation (default: 300)")
    p_conv.add_argument("--diff-dir", default=None, help="Optional directory to save amplified diff PNGs")
    p_conv.add_argument("--no-visual", action="store_true", help="Skip visual rendering comparison")
    p_conv.add_argument("--no-forms", action="store_true", help="Skip nested Form XObjects")
    p_conv.add_argument("--no-appearances", action="store_true", help="Skip Annotation/AcroForm Appearances")
    p_conv.add_argument(
        "--prune-fonts",
        action="store_true",
        help="Remove orphaned /Font entries from /Resources when all text objects are converted",
    )
    p_conv.set_defaults(func=cmd_convert)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
