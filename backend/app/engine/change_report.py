"""Build change-report section diffs and fixture/heuristic categorizations."""
from __future__ import annotations

from app.engine.baseline_sections import draft_section_plaintext, normalize_compare_plaintext
from app.engine.rewrite_policy import DIALED_SECTIONS, fallback_notes
from app.engine.subject_specs import find_omitted_baseline_specs
from app.models.schemas import (
    BaselineSections,
    ChangeItem,
    ChangeReport,
    FactLedger,
    OmittedBaselineItem,
    PdpDraft,
    ResolvedRewritePolicy,
    RewriteFallback,
    RewriteLevel,
    SectionDiff,
)


def _intensity_for(resolved: ResolvedRewritePolicy, section: str) -> RewriteLevel | None:
    if section == "title":
        return resolved.title
    if section == "overview":
        return resolved.overview
    if section == "features":
        return resolved.features
    if section == "specifications":
        return resolved.specifications
    return None


def build_section_diffs(
    baseline: BaselineSections,
    draft: PdpDraft,
    effective: ResolvedRewritePolicy,
    *,
    requested: ResolvedRewritePolicy | None = None,
    fallbacks: list[RewriteFallback] | None = None,
) -> list[SectionDiff]:
    baseline_map = {
        "title": baseline.title,
        "overview": baseline.overview_text,
        "features": baseline.features_text,
        "specifications": baseline.specifications_text,
        "faqs": "",
        "comparison": "",
        "site_benefits": "",
    }
    unavailable = {f.section for f in (fallbacks or [])}
    sections = list(DIALED_SECTIONS) + ["faqs", "comparison", "site_benefits"]
    out: list[SectionDiff] = []
    for section in sections:
        before = normalize_compare_plaintext(
            (baseline_map.get(section) or "").strip(),
            section=section,
        )
        after = normalize_compare_plaintext(
            draft_section_plaintext(draft, section),
            section=section,
        )
        # Skip empty additive sections that were never present and remain empty
        if section in {"faqs", "comparison", "site_benefits"} and not before and not after:
            continue
        req = _intensity_for(requested, section) if requested else None
        out.append(
            SectionDiff(
                section=section,
                intensity=_intensity_for(effective, section),
                baseline=before,
                draft=after,
                baseline_unavailable=section in unavailable,
                requested_intensity=req,
            )
        )
    return out


def heuristic_changes(
    sections: list[SectionDiff],
    *,
    fallbacks: list[RewriteFallback] | None = None,
) -> list[ChangeItem]:
    """Offline/fixture categorization without an LLM."""
    items: list[ChangeItem] = []
    for f in fallbacks or []:
        items.append(
            ChangeItem(
                section=f.section,
                category="structure_only",
                summary=(
                    f"Baseline {f.section} unavailable — rewrite intensity defaulted from "
                    f"{f.requested} to {f.effective}."
                ),
                before="",
                after="",
            )
        )
    for s in sections:
        before = (s.baseline or "").strip()
        after = (s.draft or "").strip()
        if s.baseline_unavailable:
            # Already covered by explicit fallback items above
            if not after:
                continue
            items.append(
                ChangeItem(
                    section=s.section,
                    category="added_from_evidence",
                    summary=(
                        f"{s.section.capitalize()} authored from verified claims "
                        f"(no usable baseline; effective intensity heavy)."
                    ),
                    before="",
                    after=after[:400],
                )
            )
            continue
        if not before and after:
            items.append(
                ChangeItem(
                    section=s.section,
                    category="added_from_evidence",
                    summary=f"Added {s.section} content not present on the subject page.",
                    before="",
                    after=after[:400],
                )
            )
        elif before and not after:
            items.append(
                ChangeItem(
                    section=s.section,
                    category="structure_only",
                    summary=f"Removed {s.section} content from the draft.",
                    before=before[:400],
                    after="",
                )
            )
        elif before and after and before == after:
            items.append(
                ChangeItem(
                    section=s.section,
                    category="preserved",
                    summary=f"{s.section.capitalize()} wording preserved from baseline.",
                    before=before[:200],
                    after=after[:200],
                )
            )
        elif before and after:
            items.append(
                ChangeItem(
                    section=s.section,
                    category="structure_only",
                    summary=f"{s.section.capitalize()} rewritten relative to baseline (details need live review).",
                    before=before[:300],
                    after=after[:300],
                )
            )
    return items


def assemble_change_report(
    *,
    effective: ResolvedRewritePolicy,
    baseline: BaselineSections,
    draft: PdpDraft,
    requested: ResolvedRewritePolicy | None = None,
    fallbacks: list[RewriteFallback] | None = None,
    ledger: FactLedger | None = None,
    summary: str = "",
    changes: list[ChangeItem] | None = None,
) -> ChangeReport:
    requested_policy = requested or effective
    fb = list(fallbacks or [])
    sections = build_section_diffs(
        baseline,
        draft,
        effective,
        requested=requested_policy,
        fallbacks=fb,
    )
    omitted_raw = find_omitted_baseline_specs(
        baseline_specs_text=next(
            (s.baseline for s in sections if s.section == "specifications"),
            baseline.specifications_text,
        ),
        draft_attributes=[s.attribute for s in draft.specifications],
        ledger=ledger or FactLedger(),
    )
    omitted = [OmittedBaselineItem.model_validate(x) for x in omitted_raw]

    notes = fallback_notes(fb)
    default_summary = (
        f"Rewrite policy default={effective.default}; "
        f"title={effective.title}, overview={effective.overview}, "
        f"features={effective.features}, specifications={effective.specifications}."
    )
    if notes:
        default_summary = (
            f"{default_summary} Baseline fallbacks: " + "; ".join(notes) + "."
        )
    if omitted:
        attrs = ", ".join(o.attribute for o in omitted[:8])
        more = f" (+{len(omitted) - 8} more)" if len(omitted) > 8 else ""
        default_summary = (
            f"{default_summary} Baseline specification rows omitted from draft: "
            f"{attrs}{more}."
        )

    base_changes = changes if changes is not None else heuristic_changes(sections, fallbacks=fb)
    if omitted and changes is None:
        base_changes = list(base_changes) + [
            ChangeItem(
                section="specifications",
                category="structure_only",
                summary=(
                    f"Baseline specification omitted ({o.reason.replace('_', ' ')}): "
                    f"{o.attribute} = {o.baseline_value}"
                ),
                before=f"{o.attribute}: {o.baseline_value}",
                after="",
            )
            for o in omitted
        ]

    return ChangeReport(
        rewrite_policy=effective,
        requested_rewrite_policy=requested_policy,
        fallbacks=fb,
        omitted_unverified=omitted,
        summary=summary or default_summary,
        sections=sections,
        changes=base_changes,
    )
