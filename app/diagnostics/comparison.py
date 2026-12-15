"""Pixel-by-pixel and tile-level visual comparison of original vs outlined PDFs via pypdfium2 (Apache-2.0)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pypdfium2 as pdfium
from PIL import Image


@dataclass
class PageVisualMetrics:
    page_number: int
    width_px: int
    height_px: int
    mean_abs_diff: float       # 0..255 across all pixels & channels
    rmse: float                # Root mean square error 0..255
    max_abs_diff: int          # Peak single-pixel diff
    changed_pixel_ratio: float # Ratio of pixels with channel diff > 24
    max_tile_16x16_diff: float # Peak local 16x16px block net mean error
    passed: bool


@dataclass
class VisualComparisonReport:
    dpi: int
    passed: bool
    status_label: str  # "passed" | "failed" | "skipped"
    max_mean_abs_diff: float = 0.0
    max_tile_diff: float = 0.0
    pages: list[PageVisualMetrics] = field(default_factory=list)
    diff_images: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_pdfs_visually(
    original_pdf: Path,
    outlined_pdf: Path,
    dpi: int = 300,
    max_allowed_mae: float = 2.5,
    max_allowed_changed_ratio: float = 0.02,
    max_allowed_tile_diff: float = 28.0,
    save_diff_dir: Path | None = None,
) -> VisualComparisonReport:
    """Render both PDFs under identical deterministic PDFium settings and compute difference metrics.

    Accounts for minor sub-pixel anti-aliasing / font-hinting differences along glyph edges
    while catching any missing, shifted, mis-scaled, or mis-colored glyph via 16x16px local tile analysis.
    """
    doc_orig = pdfium.PdfDocument(str(original_pdf))
    doc_out = pdfium.PdfDocument(str(outlined_pdf))
    scale = dpi / 72.0

    try:
        if len(doc_orig) != len(doc_out):
            return VisualComparisonReport(
                dpi=dpi,
                passed=False,
                status_label="failed",
                notes=[f"Page count mismatch: {len(doc_orig)} vs {len(doc_out)}"],
            )

        page_metrics: list[PageVisualMetrics] = []
        diff_paths: list[str] = []
        overall_pass = True
        peak_mae = 0.0
        peak_tile = 0.0

        for idx in range(len(doc_orig)):
            page_a = doc_orig[idx]
            page_b = doc_out[idx]
            bmp_a = page_a.render(scale=scale, rev_byteorder=True)
            bmp_b = page_b.render(scale=scale, rev_byteorder=True)

            try:
                arr_a = bmp_a.to_numpy().copy()
                arr_b = bmp_b.to_numpy().copy()
            finally:
                bmp_a.close()
                bmp_b.close()
                page_a.close()
                page_b.close()

            if arr_a.shape != arr_b.shape:
                overall_pass = False
                page_metrics.append(
                    PageVisualMetrics(
                        page_number=idx + 1,
                        width_px=int(arr_a.shape[1]),
                        height_px=int(arr_a.shape[0]),
                        mean_abs_diff=255.0,
                        rmse=255.0,
                        max_abs_diff=255,
                        changed_pixel_ratio=1.0,
                        max_tile_16x16_diff=255.0,
                        passed=False,
                    )
                )
                continue

            diff_signed = arr_a.astype(np.float32) - arr_b.astype(np.float32)
            abs_diff = np.abs(diff_signed)

            mae = float(abs_diff.mean())
            rmse = float(np.sqrt((diff_signed ** 2).mean()))
            max_diff = int(abs_diff.max()) if abs_diff.size else 0
            per_px_max = abs_diff.max(axis=2)
            changed_ratio = float((per_px_max > 24.0).mean())
            tile_err = _compute_peak_tile_net_error(diff_signed, tile_size=16)

            peak_mae = max(peak_mae, mae)
            peak_tile = max(peak_tile, tile_err)

            page_ok = (
                mae <= max_allowed_mae
                and changed_ratio <= max_allowed_changed_ratio
                and tile_err <= max_allowed_tile_diff
            )
            if not page_ok:
                overall_pass = False

            page_metrics.append(
                PageVisualMetrics(
                    page_number=idx + 1,
                    width_px=int(arr_a.shape[1]),
                    height_px=int(arr_a.shape[0]),
                    mean_abs_diff=round(mae, 5),
                    rmse=round(rmse, 5),
                    max_abs_diff=max_diff,
                    changed_pixel_ratio=round(changed_ratio, 6),
                    max_tile_16x16_diff=round(tile_err, 4),
                    passed=page_ok,
                )
            )

            if save_diff_dir is not None:
                save_diff_dir.mkdir(parents=True, exist_ok=True)
                amplified = np.clip(abs_diff * 4.0, 0, 255).astype(np.uint8)
                diff_file = save_diff_dir / f"{outlined_pdf.stem}_page{idx + 1}_diff.png"
                Image.fromarray(amplified).save(diff_file)
                diff_paths.append(str(diff_file))

        return VisualComparisonReport(
            dpi=dpi,
            passed=overall_pass,
            status_label="passed" if overall_pass else "failed",
            max_mean_abs_diff=round(peak_mae, 5),
            max_tile_diff=round(peak_tile, 4),
            pages=page_metrics,
            diff_images=diff_paths,
        )
    finally:
        doc_orig.close()
        doc_out.close()


def _compute_peak_tile_net_error(diff_signed: np.ndarray, tile_size: int = 16) -> float:
    """Compute maximum net mean channel shift across non-overlapping `tile_size x tile_size` blocks."""
    h, w, c = diff_signed.shape
    th = (h // tile_size) * tile_size
    tw = (w // tile_size) * tile_size
    if th == 0 or tw == 0:
        return float(np.abs(diff_signed.mean(axis=(0, 1))).max())
    cropped = diff_signed[:th, :tw, :]
    reshaped = cropped.reshape(th // tile_size, tile_size, tw // tile_size, tile_size, c)
    tile_means = np.abs(reshaped.mean(axis=(1, 3)))
    return float(tile_means.max())
