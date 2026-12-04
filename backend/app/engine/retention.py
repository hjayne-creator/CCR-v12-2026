"""Baseline retention audit: track salient baseline concepts into the draft.

Run #5 lesson: on `light`, verified baseline wording (manoeuvrability,
high-quality nylon wheels) vanished with no rule noticing. This module makes
deletion an auditable event: every tracked concept is retained, or deleted
with a justification (banned / promotional-only / no verified claim /
duplicate). Unjustified deletions surface as RET-001 in QC and in the
change report.
"""
from __future__ import annotations

import re

from app.engine.baseline_sections import draft_section_plaintext
from app.models.schemas import (
    BaselineSections,
    FactLedger,
    PdpDraft,
    ResolvedRewritePolicy,
    RetentionItem,
)

# Benefit / quality concepts worth tracking in overview prose. Stems, UK forms.
_OVERVIEW_CONCEPTS: dict[str, tuple[str, ...]] = {
    "manoeuvrability": ("manoeuvr",),
    "power": ("power",),
    "durability": ("durab",),
    "compact": ("compact",),
    "portable": ("portable", "portability"),
    "heavy-duty": ("heavy-duty", "heavy duty"),
    "lightweight": ("lightweight", "light weight"),
    "quiet operation": ("quiet", "noise"),
    "floor protection": ("floor",),
    "ease of use": ("easy to use", "ease of use", "easy operation"),
}

_EVALUATIVE_QUALIFIERS = (
    "high-quality",
    "high quality",
    "premium",
    "durable",
    "heavy-duty",
    "heavy duty",
    "professional",
    "superior",
    "advanced",
)

_CTA_MARKERS = ("upgrade your", "buy now", "order now", "shop now", "click", "add to basket", "add to cart")
_STOP = {"the", "a", "an", "and", "or", "for", "with", "to", "of", "in", "on", "your", "our"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _content_tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-']+", (text or "").lower()) if t not in _STOP and len(t) > 2]


def _section_level(policy: ResolvedRewritePolicy | None, section: str) -> str | None:
    if policy is None:
        return None
    return getattr(policy, section, None)


def _claim_blob(ledger: FactLedger | None) -> str:
    if ledger is None:
        return ""
    parts: list[str] = []
    for c in ledger.claims:
        if c.status != "VERIFIED":
            continue
        parts.append(c.statement or "")
        parts.extend(ev.excerpt or "" for ev in c.evidence or [])
    return _norm(" ".join(parts))


def _covered(concept_tokens: list[str], claim_blob: str) -> bool:
    if not claim_blob:
        return False
    hits = [t for t in concept_tokens if t.rstrip("e") in claim_blob or t in claim_blob]
    return len(hits) >= max(1, min(2, len(concept_tokens)))


def audit_retention(
    *,
    baseline: BaselineSections,
    draft: PdpDraft,
    effective: ResolvedRewritePolicy | None,
    ledger: FactLedger | None = None,
    banned_terms: list[str] | None = None,
) -> list[RetentionItem]:
    """Concepts in light/medium baseline sections that must survive or be justified."""
    items: list[RetentionItem] = []
    claim_blob = _claim_blob(ledger)
    banned = [b.lower() for b in (banned_terms or [])]

    def record(section: str, concept: str, tokens: list[str], excerpt: str) -> None:
        level = _section_level(effective, section)
        if level not in ("light", "medium"):
            return
        draft_text = _norm(draft_section_plaintext(draft, section))

        def _collapse(tok: str) -> str:
            # Spelling corrections (3-Tonnne -> 3-tonne) are not deletions.
            return re.sub(r"(.)\1+", r"\1", tok)

        draft_collapsed = " ".join(_collapse(w) for w in draft_text.split())
        present = all(t in draft_text or _collapse(t) in draft_collapsed for t in tokens) if tokens else False
        if not present and tokens:
            # Stem match (manoeuvr* covers manoeuvrability/manoeuvrable)
            present = all(any(w.startswith(t[:7]) for w in draft_text.split()) if len(t) > 6 else t in draft_text for t in tokens)
        if present:
            items.append(RetentionItem(section=section, concept=concept, status="retained", baseline_excerpt=excerpt[:160]))
            return
        low_excerpt = excerpt.lower()
        if any(b in low_excerpt and b in concept.lower() for b in banned):
            reason = "banned"
        elif any(m in low_excerpt for m in _CTA_MARKERS):
            reason = "promotional_only"
        elif not _covered(tokens or _content_tokens(concept), claim_blob):
            reason = "no_verified_claim"
        else:
            reason = ""
        items.append(
            RetentionItem(
                section=section,
                concept=concept,
                status="deleted_justified" if reason else "deleted_unjustified",
                reason=reason,
                baseline_excerpt=excerpt[:160],
            )
        )

    # Overview: tracked benefit concepts in baseline prose
    overview = baseline.overview_text or ""
    low_overview = overview.lower()
    for concept, stems in _OVERVIEW_CONCEPTS.items():
        if any(s in low_overview for s in stems):
            sentence = next((s for s in re.split(r"(?<=[.!])\s+", overview) if any(st in s.lower() for st in stems)), overview)
            record("overview", concept, [stems[0]], sentence.strip())

    # Features: each baseline bullet's head concept + any evaluative qualifier
    for line in (baseline.features_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        body = re.sub(r"^[-*•]\s+", "", s).replace("**", "")
        label = re.split(r"[:—\-]\s", body, maxsplit=1)[0].strip()
        if not label or len(label) > 70:
            continue
        if label.lower().rstrip(":") in {"perfect for", "ideal for", "suitable for"}:
            continue
        tokens = _content_tokens(label)
        # Drop evaluative qualifiers from the head-concept tokens; tracked separately
        head_tokens = [t for t in tokens if t not in {"high-quality", "high", "quality", "premium", "durable"}]
        if head_tokens:
            record("features", " ".join(head_tokens), head_tokens[:3], body)
        low_label = label.lower()
        for q in _EVALUATIVE_QUALIFIERS:
            if q in low_label:
                record("features", f"{q} ({label})", [q.split()[0]], body)
                break
    return items


def unjustified_deletions(items: list[RetentionItem]) -> list[RetentionItem]:
    return [i for i in items if i.status == "deleted_unjustified"]
