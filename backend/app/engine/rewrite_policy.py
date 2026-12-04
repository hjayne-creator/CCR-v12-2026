"""Rewrite intensity policy: resolve defaults and band instructions for write/QC."""
from __future__ import annotations

from typing import Any

from app.models.schemas import (
    BaselineSections,
    ResolvedRewritePolicy,
    RewriteFallback,
    RewriteLevel,
    RewritePolicy,
)

DEFAULT_REWRITE_LEVEL: RewriteLevel = "medium"
BASELINE_MIN_CHARS = {
    "title": 3,
    "overview": 20,
    "features": 12,
    "specifications": 12,
}

BAND_INSTRUCTIONS: dict[RewriteLevel, str] = {
    "light": (
        "Edit in place against the baseline for this section. Preserve sentence order and "
        "phrasing where still true and policy-compliant. Change only: unsupported or false "
        "claims, banned marketing language, spelling/terminology fixes, and clearly "
        "decision-critical missing verified facts. Prefer the smallest wording change. "
        "Verified baseline qualifiers and benefits (e.g. 'High-Quality Nylon Wheels', "
        "'manoeuvrability') MUST be retained — this band outranks generic style guidance "
        "to remove marketing adjectives, which applies to newly authored copy. Every "
        "baseline concept deleted without a banned/contradicted/duplicate/promotional "
        "justification is a RET-001 failure. "
        "Do not relocate baseline content into a different draft section (e.g. do not move "
        "features/use-case bullets into overview) when this section's intensity is light."
    ),
    "medium": (
        "Keep this section's role and rough skeleton from the baseline. You may rewrite "
        "sentences and reorder for clarity. Cover material verified claims. Prefer keeping "
        "baseline feature/use-case clusters in features rather than moving them to overview. "
        "Do not freely re-author from scratch when baseline content is still accurate."
    ),
    "heavy": (
        "Author this section from the verified claims ledger. Use the baseline only as "
        "optional reference for product context — do not preserve customer phrasing or structure."
    ),
}

TITLE_BAND_INSTRUCTIONS: dict[RewriteLevel, str] = {
    "light": (
        "Keep the customer's title wording and token order wherever still accurate and "
        "within title_max_chars. Only fix false/unsupported claims, banned terms, spelling, "
        "or clearly missing brand/model/category tokens required by SEO rules."
    ),
    "medium": (
        "Prefer the baseline title structure (brand + model + key specs) but you may "
        "reorder or tighten phrasing for clarity and SEO. Stay within title_max_chars."
    ),
    "heavy": (
        "Write a new title from verified claims: brand + model/size + category + useful "
        "verified specs; keep under title_max_chars. Baseline title is reference only."
    ),
}


def parse_rewrite_policy(raw: RewritePolicy | dict[str, Any] | None) -> RewritePolicy:
    if raw is None:
        return RewritePolicy(default=DEFAULT_REWRITE_LEVEL)
    if isinstance(raw, RewritePolicy):
        return raw
    if isinstance(raw, dict):
        return RewritePolicy.model_validate(raw)
    return RewritePolicy(default=DEFAULT_REWRITE_LEVEL)


def resolve_rewrite_policy(raw: RewritePolicy | dict[str, Any] | None) -> ResolvedRewritePolicy:
    policy = parse_rewrite_policy(raw)
    default = policy.default or DEFAULT_REWRITE_LEVEL
    return ResolvedRewritePolicy(
        default=default,
        title=policy.title or default,
        overview=policy.overview or default,
        features=policy.features or default,
        specifications=policy.specifications or default,
    )


DIALED_SECTIONS = ("title", "overview", "features", "specifications")


def band_instructions_for(resolved: ResolvedRewritePolicy) -> dict[str, str]:
    return {
        "title": TITLE_BAND_INSTRUCTIONS[resolved.title],
        "overview": BAND_INSTRUCTIONS[resolved.overview],
        "features": BAND_INSTRUCTIONS[resolved.features],
        "specifications": BAND_INSTRUCTIONS[resolved.specifications],
    }


def policy_from_run_overrides(overrides: dict[str, Any] | None) -> ResolvedRewritePolicy:
    raw = (overrides or {}).get("rewrite_policy")
    return resolve_rewrite_policy(raw)


def _baseline_text_for(baseline: BaselineSections, section: str) -> str:
    if section == "title":
        return baseline.title or ""
    if section == "overview":
        return baseline.overview_text or ""
    if section == "features":
        return baseline.features_text or ""
    if section == "specifications":
        return baseline.specifications_text or ""
    return ""


def baseline_section_available(baseline: BaselineSections, section: str) -> bool:
    text = _baseline_text_for(baseline, section).strip()
    return len(text) >= BASELINE_MIN_CHARS.get(section, 1)


def apply_baseline_fallbacks(
    requested: ResolvedRewritePolicy,
    baseline: BaselineSections,
) -> tuple[ResolvedRewritePolicy, list[RewriteFallback]]:
    """Force dialed sections with no usable baseline to heavy; return effective policy + flags."""
    title: RewriteLevel = requested.title
    overview: RewriteLevel = requested.overview
    features: RewriteLevel = requested.features
    specifications: RewriteLevel = requested.specifications
    fallbacks: list[RewriteFallback] = []

    def _force_heavy(section: str, current: RewriteLevel) -> RewriteLevel:
        fallbacks.append(
            RewriteFallback(
                section=section,
                requested=current,
                effective="heavy",
                reason="baseline_unavailable",
            )
        )
        return "heavy"

    if not baseline_section_available(baseline, "title"):
        title = _force_heavy("title", title)
    if not baseline_section_available(baseline, "overview"):
        overview = _force_heavy("overview", overview)
    if not baseline_section_available(baseline, "features"):
        features = _force_heavy("features", features)
    if not baseline_section_available(baseline, "specifications"):
        specifications = _force_heavy("specifications", specifications)

    effective = ResolvedRewritePolicy(
        default=requested.default,
        title=title,
        overview=overview,
        features=features,
        specifications=specifications,
    )
    return effective, fallbacks


def fallback_notes(fallbacks: list[RewriteFallback]) -> list[str]:
    return [
        (
            f"{f.section}: baseline unavailable — requested {f.requested}, "
            f"defaulted to {f.effective}"
        )
        for f in fallbacks
    ]
