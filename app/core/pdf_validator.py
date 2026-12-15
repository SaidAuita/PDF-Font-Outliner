"""Mandatory 11-point post-conversion PDF Validator (ISO 32000-1 & Prepress Verification)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium

from app.core.pdf_analyzer import analyze_open_pdf
from app.core.pdf_parser import open_pdf
from app.core.pdf_rewriter import RewriteSummary
from app.diagnostics.color_report import compare_prepress_attributes, extract_icc_hashes
from app.diagnostics.comparison import VisualComparisonReport, compare_pdfs_visually
from app.diagnostics.font_report import inspect_residual_fonts
from app.diagnostics.poppler_check import PopplerFontCheckResult, check_with_pdffonts
from app.diagnostics.structure_report import collect_vector_and_image_stats


@dataclass
class ValidationResult:
    """Comprehensive post-conversion validation result and report payload."""

    status: str  # "SUCCESS" | "WARNING" | "FAILED"
    structural_ok: bool = True
    page_count_preserved: bool = True
    page_geometry_preserved: bool = True
    no_remaining_font_ops: bool = True
    no_unexpected_images: bool = True
    images_byte_identical: bool = True
    color_spaces_preserved: bool = True
    output_intent_preserved: bool = True
    spot_colors_preserved: bool = True
    overprint_preserved: bool = True
    transparency_preserved: bool = True
    vectors_remained_vector: bool = True
    visual_validation: str = "skipped"
    visual_report: VisualComparisonReport | None = None
    pdfium_extracted_chars_after: int = 0
    poppler_check: PopplerFontCheckResult | None = None
    fonts_found: int = 0
    fonts_remaining: int = 0
    vector_ops_before: int = 0
    vector_ops_after: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    report_dict: dict[str, Any] = field(default_factory=dict)


def validate_conversion(
    original_pdf: Path,
    outlined_pdf: Path,
    rewrite_summary: RewriteSummary | None = None,
    run_visual_comparison: bool = True,
    visual_dpi: int = 300,
    save_diff_dir: Path | None = None,
) -> ValidationResult:
    """Execute all 11 mandatory structural, prepress, and visual validation checks."""
    val = ValidationResult(status="SUCCESS")
    if rewrite_summary is not None:
        val.errors.extend(rewrite_summary.errors)
        val.warnings.extend(rewrite_summary.warnings)

    # 1. Structural integrity & independent TextPage cross-check via pypdfium2 (Apache-2.0)
    try:
        pdfium_doc = pdfium.PdfDocument(str(outlined_pdf))
        try:
            pdfium_pages = len(pdfium_doc)
            extracted_chars = 0
            for p_idx in range(pdfium_pages):
                pg = pdfium_doc[p_idx]
                tp = pg.get_textpage()
                try:
                    extracted_chars += len(tp.get_text_range().strip())
                finally:
                    tp.close()
                    pg.close()
            val.pdfium_extracted_chars_after = extracted_chars
        finally:
            pdfium_doc.close()
    except Exception as exc:
        val.structural_ok = False
        val.status = "FAILED"
        val.errors.append(f"PDFium failed to open output PDF: {exc}")
        val.report_dict = _build_failed_report_dict(original_pdf, outlined_pdf, val)
        return val

    try:
        with open_pdf(original_pdf) as pdf_before, open_pdf(outlined_pdf) as pdf_after:
            qpdf_problems = (
                pdf_after.check_pdf_syntax()
                if hasattr(pdf_after, "check_pdf_syntax")
                else pdf_after.check()
            )
            qpdf_errors = [p for p in qpdf_problems if "error" in str(p).lower()]
            if qpdf_errors:
                val.structural_ok = False
                val.errors.extend([f"qpdf structural error: {e}" for e in qpdf_errors])

            meta_before = analyze_open_pdf(pdf_before, str(original_pdf))
            meta_after = analyze_open_pdf(pdf_after, str(outlined_pdf))
            icc_before = extract_icc_hashes(pdf_before)
            icc_after = extract_icc_hashes(pdf_after)
            stats_before = collect_vector_and_image_stats(pdf_before)
            stats_after = collect_vector_and_image_stats(pdf_after)
            residual_after = inspect_residual_fonts(pdf_after)
    except Exception as exc:
        val.structural_ok = False
        val.status = "FAILED"
        val.errors.append(f"pikepdf failed during structural inspection: {exc}")
        val.report_dict = _build_failed_report_dict(original_pdf, outlined_pdf, val)
        return val

    val.fonts_found = meta_before.unique_font_count
    val.fonts_remaining = residual_after.fonts_remaining_count
    val.vector_ops_before = stats_before.vector_path_ops_count
    val.vector_ops_after = stats_after.vector_path_ops_count

    # 2. Page count check
    if meta_before.page_count != meta_after.page_count or meta_after.page_count != pdfium_pages:
        val.page_count_preserved = False
        val.errors.append(
            f"Page count changed: before={meta_before.page_count}, after={meta_after.page_count}"
        )

    # 3. Page geometry check (MediaBox, CropBox, BleedBox, TrimBox, ArtBox, UserUnit, Rotate)
    if meta_before.pages != meta_after.pages:
        val.page_geometry_preserved = False
        val.errors.append("Page geometry boxes, UserUnit, or Rotation changed.")

    # 4. Residual font-using text operations check + independent PDFium TextPage cross-check
    if not residual_after.is_completely_outlined:
        val.no_remaining_font_ops = False
        val.warnings.append(
            f"Residual text operations remain in: {', '.join(residual_after.locations_with_residual_text)} "
            f"(active fonts remaining: {val.fonts_remaining})."
        )
    elif val.pdfium_extracted_chars_after > 0:
        val.no_remaining_font_ops = False
        val.warnings.append(
            f"Independent PDFium TextPage still extracted {val.pdfium_extracted_chars_after} character(s)."
        )

    # Optional external Poppler (pdffonts) diagnostic cross-check if installed on PATH
    val.poppler_check = check_with_pdffonts(outlined_pdf)

    # 5. Unexpected raster images check + SHA-256 byte-for-byte image preservation
    if (
        meta_after.image_xobjects_count > meta_before.image_xobjects_count
        or stats_after.inline_images_count > stats_before.inline_images_count
    ):
        val.no_unexpected_images = False
        val.errors.append("Unexpected raster images appeared after text outlining!")

    if set(stats_before.image_xobject_hashes.values()) != set(stats_after.image_xobject_hashes.values()):
        val.images_byte_identical = False
        val.errors.append("Existing Image XObject stream bytes were altered or re-encoded!")

    # 6–10. Prepress color spaces, OutputIntent, Spot Colors, Overprint, Transparency/SoftMasks
    prepress = compare_prepress_attributes(meta_before, meta_after, icc_before, icc_after)
    val.color_spaces_preserved = prepress.color_spaces_preserved
    val.output_intent_preserved = prepress.output_intent_preserved
    val.spot_colors_preserved = prepress.spot_colors_preserved
    val.overprint_preserved = prepress.overprint_preserved
    val.transparency_preserved = prepress.transparency_preserved
    if prepress.discrepancies:
        val.errors.extend(prepress.discrepancies)

    # 11. Vector objects remained vector (and new glyph outlines added vector ops when text existed)
    if meta_before.text_objects_total > 0 and (
        rewrite_summary is None or rewrite_summary.text_objects_converted > 0
    ):
        if stats_after.vector_path_ops_count < stats_before.vector_path_ops_count:
            val.vectors_remained_vector = False
            val.errors.append(
                f"Vector path count decreased unexpectedly ({stats_before.vector_path_ops_count} -> "
                f"{stats_after.vector_path_ops_count})."
            )
    elif stats_after.vector_path_ops_count != stats_before.vector_path_ops_count:
        val.vectors_remained_vector = False
        val.errors.append("Vector path count changed when no text objects were converted.")

    # 12. Visual pixel-by-pixel & tile comparison
    if run_visual_comparison:
        vis = compare_pdfs_visually(
            original_pdf=original_pdf,
            outlined_pdf=outlined_pdf,
            dpi=visual_dpi,
            save_diff_dir=save_diff_dir,
        )
        val.visual_report = vis
        val.visual_validation = vis.status_label
        if not vis.passed:
            val.errors.append(
                f"Visual validation failed (max_mae={vis.max_mean_abs_diff}, max_tile_16x16={vis.max_tile_diff})."
            )

    # Determine final status: SUCCESS / WARNING / FAILED
    unsupported_cnt = rewrite_summary.unsupported_objects if rewrite_summary else 0
    found_cnt = rewrite_summary.text_objects_found if rewrite_summary else meta_before.text_objects_total
    converted_cnt = (
        rewrite_summary.text_objects_converted
        if rewrite_summary
        else (found_cnt - residual_after.remaining_bt_blocks)
    )

    critical_failure = (
        not val.structural_ok
        or not val.page_count_preserved
        or not val.page_geometry_preserved
        or not val.no_unexpected_images
        or not val.images_byte_identical
        or not val.color_spaces_preserved
        or not val.output_intent_preserved
        or not val.spot_colors_preserved
        or not val.overprint_preserved
        or not val.transparency_preserved
        or not val.vectors_remained_vector
        or (run_visual_comparison and val.visual_validation != "passed")
        or (found_cnt > 0 and converted_cnt == 0 and unsupported_cnt > 0)
    )

    if critical_failure:
        val.status = "FAILED"
    elif unsupported_cnt > 0 or not val.no_remaining_font_ops or meta_before.interactive_acroform_fields > 0:
        val.status = "WARNING"
    else:
        val.status = "SUCCESS"

    # Build canonical report JSON matching Section 9 specification
    val.report_dict = {
        "input": original_pdf.name,
        "output": outlined_pdf.name,
        "input_full_path": str(original_pdf.resolve()),
        "output_full_path": str(outlined_pdf.resolve()),
        "pages": meta_after.page_count,
        "fonts_found": val.fonts_found,
        "fonts_remaining": val.fonts_remaining,
        "text_objects_found": found_cnt,
        "text_objects_converted": converted_cnt,
        "unsupported_objects": unsupported_cnt,
        "glyphs_outlined": rewrite_summary.glyphs_outlined if rewrite_summary else None,
        "vector_ops_before": val.vector_ops_before,
        "vector_ops_after": val.vector_ops_after,
        "images_untouched": val.images_byte_identical and val.no_unexpected_images,
        "color_spaces_preserved": val.color_spaces_preserved,
        "output_intent_preserved": val.output_intent_preserved,
        "spot_colors_preserved": val.spot_colors_preserved,
        "overprint_preserved": val.overprint_preserved,
        "transparency_preserved": val.transparency_preserved,
        "visual_validation": val.visual_validation,
        "visual_metrics": val.visual_report.to_dict() if val.visual_report else None,
        "pdfium_extracted_chars_after": val.pdfium_extracted_chars_after,
        "poppler_pdffonts": val.poppler_check.to_dict() if val.poppler_check else None,
        "warnings": val.warnings,
        "errors": val.errors,
        "status": val.status,
    }
    return val


def _build_failed_report_dict(
    original_pdf: Path,
    outlined_pdf: Path,
    val: ValidationResult,
) -> dict[str, Any]:
    return {
        "input": original_pdf.name,
        "output": outlined_pdf.name,
        "input_full_path": str(original_pdf.resolve()),
        "output_full_path": str(outlined_pdf.resolve()),
        "pages": 0,
        "fonts_found": val.fonts_found,
        "fonts_remaining": val.fonts_remaining,
        "text_objects_found": 0,
        "text_objects_converted": 0,
        "unsupported_objects": 0,
        "color_spaces_preserved": False,
        "output_intent_preserved": False,
        "spot_colors_preserved": False,
        "overprint_preserved": False,
        "transparency_preserved": False,
        "visual_validation": "failed",
        "warnings": val.warnings,
        "errors": val.errors,
        "status": "FAILED",
    }
