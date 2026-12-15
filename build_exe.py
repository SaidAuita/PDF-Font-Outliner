"""Build script for standalone PDF_Font_Outliner.exe using PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def build() -> int:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--console",
        "--clean",
        "--noconfirm",
        "--name",
        "PDF_Font_Outliner",
        "--paths",
        str(ROOT),
        "--collect-binaries",
        "pikepdf",
        "--collect-binaries",
        "pypdfium2_raw",
        "--hidden-import",
        "fontTools.encodings.StandardEncoding",
        "--hidden-import",
        "fontTools.encodings.MacRoman",
        "--exclude-module",
        "pymupdf",
        "--exclude-module",
        "fitz",
        "--exclude-module",
        "onnxruntime",
        "--exclude-module",
        "pymupdf4llm",
        "--exclude-module",
        "pymupdf_layout",
        "--exclude-module",
        "networkx",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "protobuf",
        "--exclude-module",
        "flatbuffers",
        "--exclude-module",
        "yaml",
        "--exclude-module",
        "tabulate",
        "--exclude-module",
        "psutil",
        str(ROOT / "app" / "batch_cli.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=ROOT)
    if res.returncode == 0:
        exe = ROOT / "dist" / "PDF_Font_Outliner.exe"
        size_mb = exe.stat().st_size / (1024 * 1024) if exe.exists() else 0.0
        print(f"\nBuild succeeded: {exe} ({size_mb:.2f} MB)")
    return res.returncode


if __name__ == "__main__":
    sys.exit(build())
