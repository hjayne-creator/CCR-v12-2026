"""Comparison-table suitability helpers (CMP-001)."""
from __future__ import annotations

import re
from typing import Any, Iterable

from app.models.schemas import Claim, ComparisonTable, FactLedger, PdpDraft

# Canonical purchase-decision dimensions → match tokens in claims / titles
DEFAULT_DIMENSION_TOKENS: dict[str, tuple[str, ...]] = {
    "capacity": ("capacity", "tonne", "ton", "load", "rating"),
    "dimensions": ("dimension", "size", "length", "width", "depth", "height", "mm", "cm"),
    "min_height": ("minimum height", "min height", "minimum lift", "closed height"),
    "max_height": ("maximum height", "max height", "maximum lift", "lift height"),
    "material": ("material", "steel", "aluminium", "aluminum", "alloy"),
    "electrical_rating": ("voltage", "vdc", "vac", "amp", "watt", "hz", "electrical"),
    "mounting": ("mount", "mounting", "bracket", "fix fitting"),
    "compatibility": ("compatible", "compatibility", "fits", "suitable for"),
    "warranty": ("warranty", "guarantee"),
    "included_components": ("includes", "included", "package", "contents", "kit"),
    "weight": ("weight", "kg", "lb"),
    "wheels": ("wheel", "castor", "caster"),
    "safety": ("safety", "overload", "valve", "ce marked"),
}

_BRAND_STOP = {
    "the", "and", "for", "with", "new", "pro", "set", "kit",
    "uk", "ltd", "limited", "official", "buy", "parts", "tools",
}
# Keep "low"/"high" — they are part of product names (Low Profile), not fluff.


def normalize_label_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def brand_model_label(
    title: str,
    *,
    brand_hints: Iterable[str] | None = None,
    domain: str = "",
) -> str:
    """Prefer a short brand + model style label from a long PDP title."""
    title = normalize_label_text(title)
    if not title:
        return "Product"
    hints = [h for h in (brand_hints or []) if h]
    brand = ""
    for h in sorted(hints, key=len, reverse=True):
        if re.search(rf"\b{re.escape(h)}\b", title, re.I):
            brand = h
            break
    # Trailing " | Hawk Parts" / " - RocwooD" often carries the brand
    parts = re.split(r"\s[|–—-]\s|\s+\|\s+", title)
    core = parts[0]
    if not brand and len(parts) > 1:
        trailing = parts[-1].strip()
        # "Hawk Parts" / "Halfords UK" → first token as brand
        t_tok = re.findall(r"[A-Za-z][A-Za-z0-9'’./-]*", trailing)
        if t_tok and t_tok[0].lower() not in _BRAND_STOP:
            brand = t_tok[0]
    if not brand and domain:
        host = domain.lower()
        if host.startswith("www."):
            host = host[4:]
        root = host.split(".")[0]
        # jcb-tools → JCB; hawkparts → Hawkparts; sip-group → SIP
        root = root.split("-")[0]
        if root and root not in {"www", "shop", "store", "m"}:
            brand = root.upper() if len(root) <= 3 else root[:1].upper() + root[1:]
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’./-]*", core)
    # Drop short store-prefix noise like "SB" before a real brand token.
    if len(tokens) >= 2 and len(tokens[0]) <= 2 and re.search(r"[A-Za-z]", tokens[1]):
        tokens = tokens[1:]
    kept: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in _BRAND_STOP and len(kept) >= 2:
            continue
        kept.append(tok)
        if len(kept) >= 8:
            break
    label = " ".join(kept) if kept else title
    if brand and brand.lower() not in label.lower():
        label = f"{brand} {label}"
    # Trim trailing duplicate brand token (e.g. "... Jack SGS")
    bits = label.split()
    if len(bits) > 2 and brand and bits[-1].lower() == brand.lower() and bits[0].lower() == brand.lower():
        label = " ".join(bits[:-1])
    return normalize_label_text(label)[:80]


def extract_spec_keys(
    texts: Iterable[str],
    *,
    dimension_tokens: dict[str, tuple[str, ...]] | None = None,
) -> set[str]:
    """Map free text / claim statements onto canonical dimension keys."""
    dims = dimension_tokens or DEFAULT_DIMENSION_TOKENS
    blob = " ".join(t for t in texts if t).lower()
    if not blob:
        return set()
    found: set[str] = set()
    for key, tokens in dims.items():
        if any(tok in blob for tok in tokens):
            found.add(key)
    return found


def claim_texts_for_source(ledger: FactLedger, source_id: int) -> list[str]:
    texts: list[str] = []
    for claim in ledger.claims:
        if claim.status != "VERIFIED":
            continue
        if any(ev.source_id == source_id for ev in claim.evidence):
            texts.append(claim.statement)
            for ev in claim.evidence:
                if ev.source_id == source_id:
                    texts.append(ev.excerpt)
    return texts


def build_dimension_token_map(attribute_examples: list[str] | None) -> dict[str, tuple[str, ...]]:
    dims = dict(DEFAULT_DIMENSION_TOKENS)
    for ex in attribute_examples or []:
        key = re.sub(r"[^a-z0-9]+", "_", ex.lower()).strip("_")
        if not key:
            continue
        tokens = tuple({key.replace("_", " "), *(w for w in key.split("_") if len(w) > 2)})
        dims[key] = tokens
    return dims


def suitable_alternatives(
    *,
    ledger: FactLedger,
    alternatives: list[dict[str, Any]],
    subject_source_id: int | None,
    min_overlap: int = 2,
    attribute_examples: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Keep alternatives that share enough verified spec dimensions with the subject."""
    dims = build_dimension_token_map(attribute_examples)
    subject_texts: list[str] = []
    if subject_source_id is not None:
        subject_texts = claim_texts_for_source(ledger, subject_source_id)
    # Fallback: all verified subject-leaning claims if subject id unknown
    if not subject_texts:
        subject_texts = [c.statement for c in ledger.claims if c.status == "VERIFIED"]
    subject_keys = extract_spec_keys(subject_texts, dimension_tokens=dims)

    from app.engine.insights import alternative_dedupe_key

    suitable: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for alt in alternatives:
        sid = alt.get("source_id")
        texts = claim_texts_for_source(ledger, int(sid)) if sid is not None else []
        # Per-alternative spec extraction (code-parsed rows from the alt PDP)
        # counts even when the LLM ledger made no claims citing that source.
        spec_texts = [str(t) for t in (alt.get("spec_texts") or []) if str(t).strip()]
        texts = texts + spec_texts
        if not texts:
            # No verified claims or extracted specs from this source → not suitable
            continue
        alt_keys = extract_spec_keys(texts, dimension_tokens=dims)
        overlap = subject_keys & alt_keys
        if len(overlap) >= min_overlap:
            key = alternative_dedupe_key(
                str(alt.get("url") or ""),
                str(alt.get("title") or alt.get("label") or ""),
                str(alt.get("domain") or ""),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            enriched = dict(alt)
            enriched["overlap_keys"] = sorted(overlap)
            enriched["overlap_count"] = len(overlap)
            enriched["has_specs"] = bool(spec_texts)
            suitable.append(enriched)
    return suitable


def comparison_funnel(
    *,
    planned_distinct: int,
    scraped: int,
    alternatives: list[dict[str, Any]],
    suitable: list[dict[str, Any]],
    min_alternatives: int,
) -> dict[str, Any]:
    """Stage counts so CMP omission reasons show where the funnel broke."""
    return {
        "planned_distinct": planned_distinct,
        "scraped": scraped,
        "with_specs": sum(1 for a in alternatives if a.get("spec_texts") or a.get("has_specs")),
        "suitable": len(suitable),
        "min_alternatives": min_alternatives,
    }


def drop_incomplete_comparison_rows(table: ComparisonTable | None) -> tuple[ComparisonTable | None, int]:
    """Remove rows with any blank cell. Returns (table_or_none, dropped_count)."""
    if table is None:
        return None, 0
    width = len(table.columns or [])
    kept = []
    dropped = 0
    for row in table.rows or []:
        values = list(row.values or [])
        if len(values) != width or any(not (v or "").strip() for v in values):
            dropped += 1
            continue
        kept.append(row)
    if not kept:
        return None, dropped + (0 if table.rows else 0)
    table.rows = kept
    return table, dropped


def finalize_comparison_draft(
    draft: PdpDraft,
    *,
    eligible: bool,
    drop_incomplete_rows: bool = True,
) -> list[str]:
    """Apply eligibility + incomplete-row policy. Returns auto-fix notes."""
    notes: list[str] = []
    if not eligible:
        if draft.comparison is not None:
            draft.comparison = None
            notes.append("CMP-001: omitted comparison (insufficient suitable alternatives)")
        return notes
    if draft.comparison is None:
        return notes
    if drop_incomplete_rows:
        cleaned, dropped = drop_incomplete_comparison_rows(draft.comparison)
        draft.comparison = cleaned
        if dropped:
            notes.append(f"CMP-001: dropped {dropped} incomplete comparison row(s)")
        if cleaned is None:
            notes.append("CMP-001: comparison cleared after dropping incomplete rows")
    return notes
