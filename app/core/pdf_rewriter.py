"""Non-destructive PDF Rewriter altering exclusively content streams containing converted text."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pikepdf

from app.core.content_stream import ContentStreamRewriter
from app.core.font_extractor import FontExtractorCache, Type3DiagnosticInfo
from app.core.glyph_outliner import GlyphOutliner
from app.core.pdf_parser import iter_content_targets, open_pdf


@dataclass
class RewriteOptions:
    """Configuration flags controlling which PDF streams are traversed."""

    process_form_xobjects: bool = True
    process_appearance_streams: bool = True
    remove_unused_resources: bool = False  # Phase 1 requirement §4.6: do NOT remove resources initially


@dataclass
class RewriteSummary:
    """Aggregated outcome of rewriting a PDF document."""

    input_path: str
    output_path: str
    pages_count: int = 0
    streams_inspected: int = 0
    streams_modified: int = 0
    text_objects_found: int = 0
    text_objects_converted: int = 0
    unsupported_objects: int = 0
    glyphs_outlined: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    type3_diagnostics: list[Type3DiagnosticInfo] = field(default_factory=list)


def convert_pdf_to_outlines(
    input_path: Path,
    output_path: Path,
    options: RewriteOptions | None = None,
) -> RewriteSummary:
    """Open `input_path`, replace text operations with vector outlines, and save to `output_path`.

    Strictly preserves images, ICC profiles, OutputIntents, Spot/Separation/DeviceN color spaces,
    Transparency Groups, Soft Masks, Overprint settings, and page boxes without re-encoding.
    """
    opts = options or RewriteOptions()
    src = input_path.resolve()
    dst = output_path.resolve()
    if src == dst:
        raise ValueError(f"Refusing to overwrite original PDF: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    summary = RewriteSummary(input_path=str(src), output_path=str(dst))

    with open_pdf(src) as pdf:
        summary.pages_count = len(pdf.pages)
        font_cache = FontExtractorCache()
        outliner = GlyphOutliner()
        stream_rewriter = ContentStreamRewriter(font_cache=font_cache, outliner=outliner)

        targets = list(
            iter_content_targets(
                pdf,
                include_form_xobjects=opts.process_form_xobjects,
                include_appearances=opts.process_appearance_streams,
            )
        )

        # Track /Resources dicts eligible for safe unused /Font pruning
        res_has_unconverted: dict[tuple[int, int], bool] = {}
        res_by_key: dict[tuple[int, int], pikepdf.Dictionary] = {}

        for target in targets:
            summary.streams_inspected += 1
            res = stream_rewriter.rewrite_target(
                owner=target.owner,
                resources=target.resources,
                location_label=target.label,
            )
            summary.text_objects_found += res.text_objects_found
            summary.text_objects_converted += res.text_objects_converted
            summary.unsupported_objects += res.unsupported_objects
            summary.glyphs_outlined += res.glyphs_outlined
            summary.errors.extend(res.errors)
            summary.type3_diagnostics.extend(res.type3_diagnostics)

            res_key = target.resources.objgen if target.resources.objgen != (0, 0) else (id(target.resources), -1)
            res_by_key[res_key] = target.resources
            if res.unsupported_objects > 0:
                res_has_unconverted[res_key] = True
            else:
                res_has_unconverted.setdefault(res_key, False)

            if res.modified and res.new_bytes is not None:
                summary.streams_modified += 1
                if target.kind == "page":
                    assert isinstance(target.owner, pikepdf.Page)
                    target.owner.Contents = pdf.make_stream(res.new_bytes)
                else:
                    assert isinstance(target.owner, pikepdf.Stream)
                    target.owner.write(res.new_bytes)

        # Optional safe pruning of orphaned /Font dictionaries when zero unconverted text remains
        if opts.remove_unused_resources and summary.unsupported_objects == 0:
            for res_key, rdict in res_by_key.items():
                if not res_has_unconverted.get(res_key, True) and "/Font" in rdict:
                    del rdict["/Font"]

        # Save without recompressing existing untouched streams (images, ICC profiles, untouched XObjects)
        pdf.save(
            dst,
            recompress_flate=False,
            preserve_pdfa=True,
        )

    return summary
