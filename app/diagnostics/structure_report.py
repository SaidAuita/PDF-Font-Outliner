"""Structural metrics (vector paths, image stream hashes, JSON and HTML report serialization)."""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pikepdf

from app.core.pdf_parser import iter_content_targets

VECTOR_PATH_OPS = {"m", "l", "c", "v", "y", "h", "re"}
INLINE_IMAGE_OPS = {"BI", "ID", "EI"}


@dataclass
class VectorAndImageStats:
    """Counts of vector path primitives and SHA-256 digests of all Image XObjects."""

    vector_path_ops_count: int = 0
    inline_images_count: int = 0
    image_xobject_hashes: dict[tuple[int, int], str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.image_xobject_hashes is None:
            self.image_xobject_hashes = {}


def collect_vector_and_image_stats(pdf: pikepdf.Pdf) -> VectorAndImageStats:
    """Count vector path operators and hash raw bytes of all Image XObjects to prove zero re-encoding."""
    stats = VectorAndImageStats()
    for target in iter_content_targets(pdf, include_form_xobjects=True, include_appearances=True):
        xo = target.resources.get("/XObject")
        if isinstance(xo, pikepdf.Dictionary):
            for _, xobj in xo.items():
                if isinstance(xobj, pikepdf.Stream) and xobj.get("/Subtype") == pikepdf.Name("/Image"):
                    og = xobj.objgen
                    if og not in stats.image_xobject_hashes:
                        raw = xobj.read_raw_bytes()
                        stats.image_xobject_hashes[og] = hashlib.sha256(raw).hexdigest()

        for _, op in pikepdf.parse_content_stream(target.owner):
            op_s = str(op)
            if op_s in VECTOR_PATH_OPS:
                stats.vector_path_ops_count += 1
            elif op_s == "BI":
                stats.inline_images_count += 1

    return stats


def write_json_report(report_data: dict[str, Any], json_path: Path) -> None:
    """Write conversion & validation report in UTF-8 JSON format."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report_data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_html_report(report_data: dict[str, Any], html_path: Path) -> None:
    """Write standalone HTML diagnostic report."""
    html_path.parent.mkdir(parents=True, exist_ok=True)
    status = str(report_data.get("status", "UNKNOWN"))
    badge_color = {"SUCCESS": "#16a34a", "WARNING": "#d97706", "FAILED": "#dc2626"}.get(
        status, "#475569"
    )

    summary_keys = [
        ("Input PDF", report_data.get("input", "")),
        ("Output PDF", report_data.get("output", "")),
        ("Pages", report_data.get("pages", 0)),
        ("Fonts Found", report_data.get("fonts_found", 0)),
        ("Fonts Remaining (Active)", report_data.get("fonts_remaining", 0)),
        ("Text Objects Found", report_data.get("text_objects_found", 0)),
        ("Text Objects Converted", report_data.get("text_objects_converted", 0)),
        ("Unsupported Objects", report_data.get("unsupported_objects", 0)),
        ("Glyphs Outlined", report_data.get("glyphs_outlined", 0)),
        ("Vector Path Ops (Before -> After)", f"{report_data.get('vector_ops_before', 0)} -> {report_data.get('vector_ops_after', 0)}"),
        ("Color Spaces Preserved", report_data.get("color_spaces_preserved")),
        ("Output Intent Preserved", report_data.get("output_intent_preserved")),
        ("Spot Colors Preserved", report_data.get("spot_colors_preserved")),
        ("Overprint Preserved", report_data.get("overprint_preserved")),
        ("Transparency Preserved", report_data.get("transparency_preserved")),
        ("Images Untouched (SHA-256)", report_data.get("images_untouched")),
        ("Visual Validation", report_data.get("visual_validation", "")),
    ]

    rows_html = "\n".join(
        f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>"
        for k, v in summary_keys
    )

    warnings_list = report_data.get("warnings", [])
    errors_list = report_data.get("errors", [])
    notes_html = ""
    if errors_list:
        items = "".join(f"<li>{html.escape(str(e))}</li>" for e in errors_list)
        notes_html += f"<h3>Errors / Failures</h3><ul class='err'>{items}</ul>"
    if warnings_list:
        items = "".join(f"<li>{html.escape(str(w))}</li>" for w in warnings_list)
        notes_html += f"<h3>Warnings</h3><ul class='warn'>{items}</ul>"

    doc = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>PDF Font Outliner Report — {html.escape(str(report_data.get("input", "")))}</title>
<style>
  body {{ font-family: Segoe UI, system-ui, sans-serif; margin: 32px; color: #1e293b; background: #f8fafc; }}
  .card {{ max-width: 880px; margin: 0 auto; background: #fff; border-radius: 10px; padding: 28px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); }}
  .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #e2e8f0; padding-bottom: 16px; }}
  .badge {{ background: {badge_color}; color: #fff; font-weight: 700; padding: 6px 14px; border-radius: 6px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
  th, td {{ text-align: left; padding: 9px 12px; border-bottom: 1px solid #f1f5f9; font-size: 14px; }}
  th {{ width: 38%; color: #475569; font-weight: 600; }}
  .err {{ color: #b91c1c; }}
  .warn {{ color: #b45309; }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <h2 style="margin:0;">PDF Font Outliner — Diagnostic Report</h2>
      <span class="badge">{html.escape(status)}</span>
    </div>
    <table>{rows_html}</table>
    {notes_html}
  </div>
</body>
</html>
"""
    html_path.write_text(doc, encoding="utf-8")
