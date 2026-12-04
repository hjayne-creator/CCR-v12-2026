"""Parse subject-page specification tables and merge missing rows into the fact ledger."""
from __future__ import annotations

import re

from app.engine.baseline_sections import extract_baseline_sections
from app.models.schemas import Claim, Evidence, FactLedger, PdpDraft, SpecRow

_SKIP_ATTRS = {
    "",
    "attribute",
    "specification",
    "specifications",
    "name",
    "value",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def clean_attribute(text: str) -> str:
    """Display-clean an attribute label: strip bullets, bold markers, trailing colon."""
    s = (text or "").strip()
    s = re.sub(r"^[-*•#>\s]+", "", s)
    s = s.replace("**", "").replace("__", "").strip()
    s = re.sub(r"^[-*•\s]+", "", s)
    # Collapse apostrophes so Jack's / Jack’s → Jacks (not "jack s")
    s = re.sub(r"[''`′’]", "", s)
    return s.rstrip(":").strip()


_CANONICAL_ATTRS = {
    "saddle": "saddle diameter",
    "jacks saddle diameter": "saddle diameter",
    "jack saddle diameter": "saddle diameter",
    "jack s saddle diameter": "saddle diameter",  # curly-apostrophe residue if uncleaned
    "h piston rod diameter": "piston rod diameter",
    "piston rod diameter": "piston rod diameter",
    "max height": "max height",
    "max lift height": "max height",
    "maximum lift height": "max height",
    "min height": "min height",
    "min lift height": "min height",
    "minimum lift height": "min height",
}


def canonical_attribute(text: str) -> str:
    """Canonical attribute key: Maximum/Max/Min/Saddle aliases collapse to one key."""
    n = _norm(clean_attribute(text))
    n = re.sub(r"\b(mm|cm|m|kg|g|cc|hp|w|db|v|ah)\b", " ", n)
    n = re.sub(r"\bmaximum\b", "max", n)
    n = re.sub(r"\bminimum\b", "min", n)
    n = re.sub(r"\s+", " ", n).strip()
    return _CANONICAL_ATTRS.get(n, n)


def _attr_key(text: str) -> str:
    """Normalize attribute labels for matching (canonical aliases + drop units)."""
    return canonical_attribute(text)


def _value_key(value: str) -> str:
    """Value key for dedupe: 500 / 500mm / 500.0 mm are the same value."""
    n = _norm(value)
    n = re.sub(r"(\d)(mm|cm|kg|tonnes?|years?)\b", r"\1", n)
    n = re.sub(r"\b(mm|cm|m|kg|g|cc|hp|w|db|v|ah|tonne|tonnes|year|years)\b", " ", n)
    n = re.sub(r"(\d) 0$", r"\1", n)  # 110.0 -> "110 0" after _norm -> 110
    return re.sub(r"\s+", " ", n).strip()


def _parse_table_lines(text: str, *, dedupe: bool = True) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", c or "") for c in cells):
            continue
        if len(cells) < 2 or not cells[0] or not cells[1]:
            continue
        attr, value = clean_attribute(cells[0]), cells[1].strip()
        if attr.lower() in _SKIP_ATTRS:
            continue
        # Dedupe on canonical attribute + value so `Max Height: 500` and
        # `Maximum Height: 500mm` are one row, not two.
        key = f"{_attr_key(attr)}={_value_key(value)}"
        if not _attr_key(attr) or (dedupe and key in seen):
            continue
        seen.add(key)
        rows.append({"attribute": attr, "value": value, "excerpt": s})
    return rows


_BULLET_SPEC_RE = re.compile(
    r"^[-*•]\s+(?:\*\*|__)?([^:]{2,60}?)(?:\*\*|__)?:\s*(.+)$"
)
_COLON_SPEC_RE = re.compile(r"^([^:|]{2,60}?):\s*(.+)$")


def parse_spec_rows(text: str, *, dedupe: bool = True) -> list[dict[str, str]]:
    """Pipe-table rows plus `- Label: value` / `Label: value` spec lines."""
    rows = _parse_table_lines(text, dedupe=dedupe)
    seen = {f"{_attr_key(r['attribute'])}={_value_key(r['value'])}" for r in rows}
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("|"):
            continue
        m = _BULLET_SPEC_RE.match(s) or _COLON_SPEC_RE.match(s)
        if not m:
            continue
        attr, value = clean_attribute(m.group(1)), m.group(2).strip().strip("*").strip()
        if attr.lower() in _SKIP_ATTRS or not value:
            continue
        # Forum/list pages yield markdown-link "attributes" — not real specs.
        # Keep bare unit parentheses like "(mm)"; reject [label](url) / raw URLs.
        if re.search(r"\[[^\]]+\]\([^)]*\)|https?://", attr) or re.search(r"https?://", value):
            continue
        if attr.strip().startswith("[") and "](" in attr:
            continue
        # Spec-like values carry a number/unit or are short catalogue values.
        if not re.search(r"\d", value) and len(value) > 40:
            continue
        key = f"{_attr_key(attr)}={_value_key(value)}"
        if not _attr_key(attr) or (dedupe and key in seen):
            continue
        seen.add(key)
        rows.append({"attribute": attr, "value": value, "excerpt": s})
    return rows


def parse_spec_table_rows(markdown: str) -> list[dict[str, str]]:
    """Extract attribute/value rows from the subject specifications / technical details table."""
    md = markdown or ""
    sections = extract_baseline_sections(markdown=md)
    if sections.specifications_text.strip():
        scoped = parse_spec_rows(sections.specifications_text)
        if scoped:
            return scoped
    return _parse_table_lines(md)


def _claim_covers_spec(claim: Claim, attribute: str, value: str) -> bool:
    blob = _norm(
        " ".join(
            [claim.statement or ""]
            + [ev.excerpt or "" for ev in (claim.evidence or [])]
        )
    )
    attr_n = _attr_key(attribute)
    val_n = _norm(value)
    if not attr_n or not blob:
        return False

    attr_hit = attr_n in blob or all(t in blob for t in attr_n.split()[:3] if t)
    if not attr_hit:
        aliases = {
            "colour": ["color", "colour"],
            "color": ["color", "colour"],
            "material": ["material", "aluminium", "aluminum", "steel"],
            "ean": ["ean", "barcode"],
            "saddle diameter": ["saddle"],
            "max height": ["max height", "maximum height", "max lift"],
            "min height": ["min height", "minimum height", "min lift"],
        }
        if attr_n in aliases:
            attr_hit = any(a in blob for a in aliases[attr_n])
        else:
            head = attr_n.split()[0]
            if head in aliases:
                attr_hit = any(a in blob for a in aliases[head])
    if not attr_hit:
        return False
    if not val_n:
        return True
    if val_n in blob:
        return True
    val_tokens = [t for t in val_n.split() if t]
    if val_tokens and val_tokens[0] in blob:
        return True
    if val_tokens:
        num = re.sub(r"\.0$", "", val_tokens[0])
        if num and num in blob:
            return True
    return False


def _next_claim_id(ledger: FactLedger) -> str:
    best = 0
    for c in ledger.claims:
        m = re.match(r"^C(\d+)$", (c.claim_id or "").strip(), re.I)
        if m:
            best = max(best, int(m.group(1)))
    return f"C{best + 1:03d}"


def merge_subject_spec_claims(
    ledger: FactLedger,
    *,
    subject_source_id: int | None,
    subject_markdown: str,
    source_label: str = "subject",
) -> FactLedger:
    """Ensure each subject technical-details table row has a claim (code-backed)."""
    if subject_source_id is None:
        return ledger
    rows = parse_spec_table_rows(subject_markdown)
    if not rows:
        return ledger

    added = 0
    for row in rows:
        attr, value, excerpt = row["attribute"], row["value"], row["excerpt"]
        # Only skip when a VERIFIED claim already covers the row. Excluded/failed
        # excerpts (common for table rows) must not block a fresh table-backed claim.
        if any(
            c.status == "VERIFIED" and _claim_covers_spec(c, attr, value)
            for c in ledger.claims
        ):
            continue
        if excerpt not in (subject_markdown or ""):
            alt = f"| {attr} | {value} |"
            if alt in subject_markdown:
                excerpt = alt
            else:
                continue
        cid = _next_claim_id(ledger)
        ledger.claims.append(
            Claim(
                claim_id=cid,
                statement=f"The listed {attr} is {value}.",
                claim_type="spec",
                evidence=[
                    Evidence(
                        source_id=subject_source_id,
                        source_label=source_label,
                        excerpt=excerpt,
                    )
                ],
                status="VERIFIED",
                target_location="specifications",
            )
        )
        added += 1

    if added:
        notes = list(ledger.enforcement_notes or [])
        notes.append(f"merged {added} subject specification table row(s) as claims")
        ledger.enforcement_notes = notes
    return ledger


def _draft_has_attr(draft_attributes: list[str], attribute: str) -> bool:
    target = _attr_key(attribute)
    if not target:
        return False
    for a in draft_attributes:
        key = _attr_key(a)
        if not key:
            continue
        if key == target or key.startswith(target) or target.startswith(key):
            return True
    return False


def classify_baseline_specs(
    *,
    baseline_specs_text: str,
    draft_attributes: list[str],
    ledger: FactLedger,
    draft_text: str = "",
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Split baseline spec rows into (truly omitted, consolidated/present elsewhere).

    Duplicate baseline representations (table row + prose row for the same
    canonical attribute/value) and alias renames (Maximum Height -> Max Height,
    Saddle -> Jacks Saddle Diameter) are consolidated, never omitted.
    """
    rows = parse_spec_rows(baseline_specs_text or "", dedupe=False)
    omitted: list[dict[str, str]] = []
    consolidated: list[dict[str, str]] = []
    seen_present: set[str] = set()
    draft_blob = _norm(draft_text)
    for row in rows:
        attr, value = row["attribute"], row["value"]
        canon_val = f"{_attr_key(attr)}={_value_key(value)}"
        if _draft_has_attr(draft_attributes, attr):
            if canon_val in seen_present:
                consolidated.append(
                    {
                        "section": "specifications",
                        "attribute": attr,
                        "baseline_value": value,
                        "reason": "consolidated_duplicate",
                    }
                )
            seen_present.add(canon_val)
            continue
        # Present in draft prose/features under another label (e.g. Saddle in a feature).
        head = _attr_key(attr).split()[0] if _attr_key(attr) else ""
        if draft_blob and head and len(head) > 3 and head in draft_blob and _norm(value).split()[0] in draft_blob:
            consolidated.append(
                {
                    "section": "specifications",
                    "attribute": attr,
                    "baseline_value": value,
                    "reason": "present_elsewhere",
                }
            )
            continue
        covering = [c for c in ledger.claims if _claim_covers_spec(c, attr, value)]
        if not covering:
            reason = "no_verified_claim"
        elif any(c.status == "VERIFIED" for c in covering):
            reason = "omitted_despite_claim"
        else:
            reason = "excluded_claim"
        omitted.append(
            {
                "section": "specifications",
                "attribute": attr,
                "baseline_value": value,
                "reason": reason,
            }
        )
    return omitted, consolidated


def find_omitted_baseline_specs(
    *,
    baseline_specs_text: str,
    draft_attributes: list[str],
    ledger: FactLedger,
    draft_text: str = "",
) -> list[dict[str, str]]:
    """Baseline spec rows truly missing from the draft, with reason vs the ledger."""
    omitted, _ = classify_baseline_specs(
        baseline_specs_text=baseline_specs_text,
        draft_attributes=draft_attributes,
        ledger=ledger,
        draft_text=draft_text,
    )
    return omitted



def dedupe_draft_specifications(draft: PdpDraft) -> list[str]:
    """Collapse duplicate draft spec rows that share a canonical attribute (+ same value).

    Prefer the cleaner label (without leading ``H -``) when merging piston/saddle aliases.
    Returns auto-fix notes.
    """
    rows = list(draft.specifications or [])
    if not rows:
        return []
    notes: list[str] = []
    best: dict[str, SpecRow] = {}
    order: list[str] = []
    for row in rows:
        key = _attr_key(row.attribute)
        if not key:
            continue
        val_key = _value_key(row.value)
        merge_key = f"{key}={val_key}" if val_key else key
        existing = best.get(merge_key)
        if existing is None:
            best[merge_key] = row
            order.append(merge_key)
            continue
        # Prefer shorter / non-"H -" attribute labels
        cand = row.attribute or ""
        cur = existing.attribute or ""
        prefer_cand = False
        if cand.lower().startswith("h -") and not cur.lower().startswith("h -"):
            prefer_cand = False
        elif cur.lower().startswith("h -") and not cand.lower().startswith("h -"):
            prefer_cand = True
        elif len(cand) < len(cur):
            prefer_cand = True
        if prefer_cand:
            # Keep claim_ids union
            row.claim_ids = list(dict.fromkeys([*(row.claim_ids or []), *(existing.claim_ids or [])]))
            best[merge_key] = row
        else:
            existing.claim_ids = list(dict.fromkeys([*(existing.claim_ids or []), *(row.claim_ids or [])]))
        notes.append(f"deduped spec '{cand}' into '{best[merge_key].attribute}'")
    new_rows = [best[k] for k in order]
    if len(new_rows) < len(rows):
        draft.specifications = new_rows
    return notes
