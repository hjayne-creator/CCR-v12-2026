"""Parse subject-page specification tables and merge missing rows into the fact ledger."""
from __future__ import annotations

import re

from app.engine.baseline_sections import extract_baseline_sections
from app.models.schemas import Claim, Evidence, FactLedger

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


def _attr_key(text: str) -> str:
    """Normalize attribute labels for matching (drop unit tokens)."""
    n = _norm(text)
    n = re.sub(r"\b(mm|cm|m|kg|g|cc|hp|w|db|v|ah)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def _parse_table_lines(text: str) -> list[dict[str, str]]:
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
        attr, value = cells[0].strip(), cells[1].strip()
        if attr.lower() in _SKIP_ATTRS:
            continue
        key = _attr_key(attr)
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append({"attribute": attr, "value": value, "excerpt": s})
    return rows


def parse_spec_table_rows(markdown: str) -> list[dict[str, str]]:
    """Extract attribute/value rows from the subject specifications / technical details table."""
    md = markdown or ""
    sections = extract_baseline_sections(markdown=md)
    if sections.specifications_text.strip():
        scoped = _parse_table_lines(sections.specifications_text)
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
        }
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


def find_omitted_baseline_specs(
    *,
    baseline_specs_text: str,
    draft_attributes: list[str],
    ledger: FactLedger,
) -> list[dict[str, str]]:
    """Baseline spec rows missing from the draft, with reason vs the ledger."""
    text = baseline_specs_text or ""
    rows = parse_spec_table_rows(text)
    if not rows:
        # Normalized compare text uses `Attr: value` lines — rebuild a pseudo-table
        synthetic_lines = []
        for line in text.splitlines():
            if ":" not in line:
                continue
            left, right = line.split(":", 1)
            left, right = left.strip(), right.strip()
            if left and right:
                synthetic_lines.append(f"| {left} | {right} |")
        rows = _parse_table_lines("\n".join(synthetic_lines))

    omitted: list[dict[str, str]] = []
    for row in rows:
        attr, value = row["attribute"], row["value"]
        if _draft_has_attr(draft_attributes, attr):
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
    return omitted
