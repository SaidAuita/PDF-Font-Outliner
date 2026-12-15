"""Prepress color, OutputIntent, ICC profile, Spot color, Overprint, and Transparency verification."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import pikepdf

from app.core.pdf_analyzer import PreflightReport


@dataclass
class PrepressPreservationReport:
    """Comparison of prepress color and transparency attributes before and after conversion."""

    color_spaces_preserved: bool = True
    output_intent_preserved: bool = True
    icc_profiles_preserved: bool = True
    spot_colors_preserved: bool = True
    overprint_preserved: bool = True
    transparency_preserved: bool = True
    discrepancies: list[str] = field(default_factory=list)


def extract_icc_hashes(pdf: pikepdf.Pdf) -> list[str]:
    """Compute SHA-256 digests of raw `/DestOutputProfile` streams in `/OutputIntents`."""
    hashes: list[str] = []
    if "/OutputIntents" in pdf.Root and isinstance(pdf.Root.OutputIntents, pikepdf.Array):
        for oi in pdf.Root.OutputIntents:
            if isinstance(oi, pikepdf.Dictionary) and "/DestOutputProfile" in oi:
                prof = oi.get("/DestOutputProfile")
                if isinstance(prof, pikepdf.Stream):
                    raw = prof.read_raw_bytes()
                    hashes.append(hashlib.sha256(raw).hexdigest())
    return hashes


def compare_prepress_attributes(
    before_meta: PreflightReport,
    after_meta: PreflightReport,
    before_icc_hashes: list[str],
    after_icc_hashes: list[str],
) -> PrepressPreservationReport:
    """Verify that all prepress attributes in `before_meta` were preserved in `after_meta`."""
    res = PrepressPreservationReport()

    if set(before_meta.color_spaces) != set(after_meta.color_spaces):
        # Note: all before color spaces must remain present; no unexpected color space conversion
        missing_cs = set(before_meta.color_spaces) - set(after_meta.color_spaces)
        added_cs = set(after_meta.color_spaces) - set(before_meta.color_spaces)
        if missing_cs or added_cs:
            res.color_spaces_preserved = False
            res.discrepancies.append(
                f"Color spaces changed: before={before_meta.color_spaces}, after={after_meta.color_spaces}"
            )

    if before_meta.output_intents != after_meta.output_intents:
        res.output_intent_preserved = False
        res.discrepancies.append(
            f"OutputIntents mismatch: before={before_meta.output_intents}, after={after_meta.output_intents}"
        )

    if before_icc_hashes != after_icc_hashes:
        res.icc_profiles_preserved = False
        res.output_intent_preserved = False
        res.discrepancies.append("OutputIntent ICC profile stream binary SHA-256 digest changed.")

    if before_meta.spot_colors != after_meta.spot_colors:
        res.spot_colors_preserved = False
        res.discrepancies.append(
            f"Spot colors mismatch: before={before_meta.spot_colors}, after={after_meta.spot_colors}"
        )

    if (
        before_meta.has_overprint != after_meta.has_overprint
        or before_meta.overprint_modes != after_meta.overprint_modes
    ):
        res.overprint_preserved = False
        res.discrepancies.append(
            f"Overprint changed: before=({before_meta.has_overprint}, {before_meta.overprint_modes}), "
            f"after=({after_meta.has_overprint}, {after_meta.overprint_modes})"
        )

    if (
        before_meta.has_transparency_groups != after_meta.has_transparency_groups
        or before_meta.has_soft_masks != after_meta.has_soft_masks
        or before_meta.blend_modes != after_meta.blend_modes
    ):
        res.transparency_preserved = False
        res.discrepancies.append(
            "Transparency / SoftMask / BlendMode attributes changed between original and output."
        )

    return res
