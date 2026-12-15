"""End-to-end validation tests across all 3 canonical sample PDFs, negative cases, and real test_PDF."""

from __future__ import annotations

from pathlib import Path

import pikepdf
import pytest

from app.core.pdf_rewriter import convert_pdf_to_outlines
from app.core.pdf_validator import validate_conversion
from tests.sample_generator import ensure_sample_pdfs

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_TEST_PDF_DIR = PROJECT_ROOT / "test_PDF"


@pytest.mark.parametrize("sample_idx", [0, 1, 2])
def test_canonical_samples_end_to_end_success(sample_idx: int, tmp_path: Path) -> None:
    samples = ensure_sample_pdfs()
    src = samples[sample_idx]
    dst = tmp_path / f"{src.stem}_outlined.pdf"

    summary = convert_pdf_to_outlines(src, dst)
    val = validate_conversion(src, dst, rewrite_summary=summary, visual_dpi=300)

    assert val.status == "SUCCESS"
    assert val.fonts_remaining == 0
    assert val.visual_validation == "passed"
    assert val.report_dict["text_objects_converted"] == val.report_dict["text_objects_found"]


def test_validator_catches_visual_corruption(tmp_path: Path) -> None:
    """Verify validator refuses to pass a PDF whose visual appearance diverged from original."""
    p1, _, _ = ensure_sample_pdfs()
    tampered = tmp_path / "tampered.pdf"
    with pikepdf.open(p1) as pdf:
        # Erase page contents so visual rendering differs dramatically
        pdf.pages[0].Contents = pdf.make_stream(b"0.95 0.96 0.98 rg 20 20 555 380 re f")
        pdf.save(tampered)

    val = validate_conversion(p1, tampered, visual_dpi=150)
    assert val.status == "FAILED"
    assert val.visual_validation == "failed"


def test_real_prepress_banner_pdf_if_present(tmp_path: Path) -> None:
    candidates = [
        p for p in REAL_TEST_PDF_DIR.glob("*.pdf") if not p.stem.endswith("_outlined")
    ] if REAL_TEST_PDF_DIR.exists() else []
    if not candidates:
        pytest.skip("No external test_PDF sample present.")

    for src in candidates:
        dst = tmp_path / f"{src.stem}_outlined.pdf"
        summary = convert_pdf_to_outlines(src, dst)
        val = validate_conversion(src, dst, rewrite_summary=summary, visual_dpi=300)
        assert val.status == "SUCCESS"
        assert val.fonts_remaining == 0
        assert val.output_intent_preserved is True
        assert val.images_byte_identical is True
        assert val.visual_validation == "passed"
