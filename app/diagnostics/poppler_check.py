"""Optional external Poppler (`pdffonts`) CLI cross-check adapter (zero bundled GPL binaries)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PopplerFontCheckResult:
    available: bool
    executable: str | None = None
    fonts_listed: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_with_pdffonts(pdf_path: Path, timeout_sec: float = 15.0) -> PopplerFontCheckResult:
    """Invoke external `pdffonts` CLI if installed on PATH to cross-verify residual fonts."""
    exe = shutil.which("pdffonts")
    if not exe:
        return PopplerFontCheckResult(available=False)

    try:
        proc = subprocess.run(
            [exe, str(pdf_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            return PopplerFontCheckResult(
                available=True,
                executable=exe,
                error=proc.stderr.strip() or f"pdffonts exited with code {proc.returncode}",
            )
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        # Skip header + dashed separator (first 2 lines)
        font_rows = lines[2:] if len(lines) > 2 else []
        return PopplerFontCheckResult(
            available=True,
            executable=exe,
            fonts_listed=font_rows,
        )
    except Exception as exc:
        return PopplerFontCheckResult(available=True, executable=exe, error=str(exc))
