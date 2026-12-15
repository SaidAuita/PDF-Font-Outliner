"""Safe file path resolution utilities ensuring original PDFs are never overwritten."""

from __future__ import annotations

from pathlib import Path


def build_output_path(
    input_pdf: Path,
    output_dir: Path | None = None,
    use_outlined_subfolder: bool = False,
    suffix: str = "_outlined",
) -> Path:
    """Compute safe output PDF path (`<stem>_outlined.pdf`), refusing to overwrite original."""
    src = input_pdf.resolve()
    if not src.exists():
        raise FileNotFoundError(f"Input PDF not found: {src}")

    target_dir = output_dir.resolve() if output_dir is not None else src.parent
    if use_outlined_subfolder:
        target_dir = target_dir / "Outlined"
    target_dir.mkdir(parents=True, exist_ok=True)

    candidate = (target_dir / f"{src.stem}{suffix}.pdf").resolve()
    if candidate == src:
        raise ValueError(f"Refusing to overwrite original PDF: {src}")
    return candidate


def build_report_paths(output_pdf: Path) -> tuple[Path, Path]:
    """Return `(json_report_path, html_report_path)` next to the output PDF."""
    out = output_pdf.resolve()
    base = out.with_suffix("")
    return base.with_name(f"{base.name}_report.json"), base.with_name(f"{base.name}_report.html")
