"""Extract baseline PDP sections from subject scrape markdown for rewrite intensity."""
from __future__ import annotations

import re

from app.models.schemas import BaselineSections, PdpDraft

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")

# Standalone label line, optionally bolded, with a trailing colon and no same-line body.
# Matches: **Key Features:** / **Features and Benefits:** / Features and Benefits: / Specifications:
# Markdown often puts the colon inside the bold markers (**Label:**).
# Does not match feature bullets like: **Double Pump:** Quickly raise loads.
_INLINE_LABEL_RE = re.compile(
    r"""^
    \s*
    (?:\*\*|__)?
    \s*
    (?P<label>[A-Za-z][A-Za-z0-9 &/+\-]{1,60}?)
    \s*
    :
    \s*
    (?:\*\*|__)?
    \s*$
    """,
    re.VERBOSE,
)

_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "overview": (
        "overview",
        "description",
        "product description",
        "product overview",
        "about this product",
        "about this item",
        "about",
        "summary",
    ),
    "features": (
        "features and benefits",
        "features & benefits",
        "feature and benefits",
        "key features",
        "product features",
        "main features",
        "features",
        "benefits",
    ),
    "specifications": (
        "technical specifications",
        "technical specs",
        "technical details",
        "product specifications",
        "product details",
        "specifications",
        "specification",
        "specs",
    ),
}


def _norm_heading(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).rstrip(":").strip()


def _match_section_key(heading: str) -> str | None:
    """Match a heading/label to a section. Prefer exact/prefix; avoid short-substring traps."""
    h = _norm_heading(heading)
    if not h:
        return None
    best_key: str | None = None
    best_len = -1
    for key, aliases in _SECTION_ALIASES.items():
        for alias in aliases:
            matched = False
            if h == alias or h.startswith(alias + " "):
                matched = True
            elif " " in alias and alias in h:
                # Multi-word aliases may appear inside longer headings
                matched = True
            elif len(alias) >= 10 and alias in h:
                matched = True
            if matched and len(alias) > best_len:
                best_key = key
                best_len = len(alias)
    return best_key


def _inline_label(line: str) -> str | None:
    m = _INLINE_LABEL_RE.match(line or "")
    if not m:
        return None
    return m.group("label").strip()


def _line_marker(line: str) -> tuple[bool, str | None]:
    """
    Returns (is_marker, section_key).
    - ATX heading that matches a section → (True, key)
    - ATX heading that does not match → (True, None)  # ends current section
    - Inline label that matches a section → (True, key)
    - Otherwise → (False, None)
    """
    hm = _HEADING_RE.match(line or "")
    if hm:
        return True, _match_section_key(hm.group(2))

    label = _inline_label(line)
    if label:
        key = _match_section_key(label)
        if key:
            return True, key
    return False, None


def extract_baseline_sections(
    *,
    title: str = "",
    markdown: str = "",
    max_chars: int = 12000,
) -> BaselineSections:
    """Split subject markdown into titled sections; fall back to leading prose as overview.

    Recognises both ATX headings (`## Features`) and standalone bold/plain labels
    (`**Key Features:**`, `Features and Benefits:`).
    """
    md = (markdown or "").strip()
    if len(md) > max_chars:
        md = md[:max_chars]

    sections: dict[str, list[str]] = {
        "overview": [],
        "features": [],
        "specifications": [],
    }
    preamble: list[str] = []
    current: str | None = None
    matched_any = False

    for line in md.splitlines():
        is_marker, key = _line_marker(line)
        if is_marker:
            if key:
                current = key
                matched_any = True
            else:
                # Unknown ATX heading ends the current known section
                current = None
            continue
        if current:
            sections[current].append(line)
        elif not matched_any:
            preamble.append(line)

    overview = "\n".join(sections["overview"]).strip()
    if not overview:
        # Leading prose before first known heading, or whole doc if no headings matched
        overview = "\n".join(preamble).strip()
        if not overview and not matched_any:
            overview = md

    # Drop a duplicate H1 title line from overview if present
    t = (title or "").strip()
    if t and overview:
        lines = overview.splitlines()
        if lines and _norm_heading(lines[0].lstrip("# ")) == _norm_heading(t):
            overview = "\n".join(lines[1:]).strip()

    return BaselineSections(
        title=t,
        overview_text=overview,
        features_text="\n".join(sections["features"]).strip(),
        specifications_text="\n".join(sections["specifications"]).strip(),
        raw_excerpt=md,
    )


def draft_section_plaintext(draft: PdpDraft, section: str) -> str:
    if section == "title":
        return (draft.title or "").strip()
    if section == "overview":
        return "\n\n".join(b.text for b in draft.overview if b.text).strip()
    if section == "features":
        lines = []
        for f in draft.features:
            label = (f.feature or "").strip()
            benefit = (f.benefit or "").strip()
            # Heading-style Perfect for: — keep as a non-bullet line
            if re.fullmatch(r"(?i)perfect for:?", label):
                lines.append("Perfect for:")
                continue
            if label and benefit:
                lines.append(f"- {label} — {benefit}")
            elif label or benefit:
                lines.append(f"- {label or benefit}")
        # Match baseline readability: blank line between feature items
        return "\n\n".join(lines).strip()
    if section == "specifications":
        return "\n".join(
            f"{s.attribute}: {s.value}".strip(": ")
            for s in draft.specifications
            if (s.attribute or s.value)
        ).strip()
    if section == "faqs":
        return "\n\n".join(
            f"Q: {q.question}\nA: {q.answer}" for q in draft.faqs if q.question or q.answer
        ).strip()
    if section == "comparison":
        if not draft.comparison:
            return ""
        cols = draft.comparison.columns or []
        lines = [" | ".join(cols)] if cols else []
        for row in draft.comparison.rows or []:
            lines.append(f"{row.dimension}: {' | '.join(row.values or [])}")
        return "\n".join(lines).strip()
    if section == "site_benefits":
        return "\n".join(f"- {b.text}" for b in draft.site_benefits if b.text).strip()
    return ""


def normalize_compare_plaintext(text: str, *, section: str = "") -> str:
    """Normalize baseline/draft text so side-by-side compare columns share one format."""
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return ""

    # Strip common markdown emphasis
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", cleaned)

    lines_out: list[str] = []
    table_rows = 0
    for line in cleaned.splitlines():
        s = line.strip()
        if not s:
            if lines_out and lines_out[-1] != "":
                lines_out.append("")
            continue

        # Markdown table → attribute: value (skip header separator / empty first cells noise)
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if cells and all(re.fullmatch(r":?-{3,}:?", c or "") for c in cells):
                continue
            if len(cells) >= 2 and (cells[0] or cells[1]):
                left, right = cells[0], cells[1]
                if left and right and left.lower() not in {"", "attribute"}:
                    lines_out.append(f"{left}: {right}")
                    table_rows += 1
                    continue
            continue

        # Bullets: "- **Label:** body" / "- Label: body" / "* Label — body"
        bullet = re.match(r"^[-*•]\s+(.*)$", s)
        body = bullet.group(1).strip() if bullet else s

        # Standalone section labels (Perfect for:) keep as short headings
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9 &/+\-]{1,40}:", body):
            lines_out.append(body.rstrip(":"))
            continue

        # Label: remainder  →  Label — remainder (features-style)
        labeled = re.match(r"^([^:—\n]{1,80}?)\s*:\s+(.+)$", body)
        if labeled and section in {"", "features", "overview", "site_benefits"}:
            label, rest = labeled.group(1).strip(), labeled.group(2).strip()
            # Avoid turning spec-like "Min Height: 80" in features prose oddly — OK as em dash too
            body = f"{label} — {rest}"

        if section in {"features", "site_benefits"} or bullet:
            if not body.startswith("- "):
                body = f"- {body}"
        lines_out.append(body)

    # Collapse excess blank lines
    compact: list[str] = []
    for line in lines_out:
        if line == "" and (not compact or compact[-1] == ""):
            continue
        compact.append(line)

    # Features: always space items like baseline (blank line between entries)
    if section == "features":
        spaced: list[str] = []
        for line in compact:
            if not line:
                continue
            if spaced:
                spaced.append("")
            spaced.append(line)
        return "\n".join(spaced).strip()

    return "\n".join(compact).strip()
