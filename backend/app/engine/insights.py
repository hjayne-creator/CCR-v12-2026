"""Gap taxonomy, atomic-concept expansion, benefits & concerns derivation.

Deterministic post-processing around the LLM fact ledger:
- Variant differences (another model/bundle) must not become subject gaps.
- Coordinated benefit lists (``combines power, manoeuvrability, and
  durability``) must become atomic claims so one concept cannot be silently
  compressed out of a claim statement (Run #5, C024).
- Benefits/concerns are derived from verified claims — an editorial layer,
  not new facts.
"""
from __future__ import annotations

import re

from app.models.schemas import (
    BenefitDerivation,
    Claim,
    ConcernItem,
    Evidence,
    FactLedger,
    GapItem,
)

_VARIANT_MARKERS = (
    "different ",
    "another ",
    "other model",
    "bundle",
    "not verified for the subject",
    "not verified for this",
    "does not specify those",
    "jack/set",
    "jack set",
)


def classify_gaps(ledger: FactLedger) -> FactLedger:
    """Populate gap_items; ledger.gaps keeps only actionable category gaps."""
    raw = list(ledger.gaps or [])
    if ledger.gap_items and len(ledger.gap_items) == len(raw):
        return ledger
    items: list[GapItem] = []
    actionable: list[str] = []
    for i, text in enumerate(raw, start=1):
        low = (text or "").lower()
        if any(m in low for m in _VARIANT_MARKERS):
            kind = "variant_difference"
        elif "not verified" in low or "unverified" in low:
            kind = "uncorroborated_competitor_claim"
        else:
            kind = "category_gap"
            actionable.append(text)
        items.append(
            GapItem(
                gap_id=f"G{i:03d}",
                text=text,
                kind=kind,  # type: ignore[arg-type]
                subject_status="not_applicable" if kind == "variant_difference" else "unknown",
            )
        )
    ledger.gap_items = items
    ledger.gaps = actionable
    if len(items) != len(actionable):
        notes = list(ledger.enforcement_notes or [])
        notes.append(
            f"classified {len(items) - len(actionable)} non-actionable gap(s) "
            "(variant difference / uncorroborated) out of GEO scope"
        )
        ledger.enforcement_notes = notes
    return ledger


_COMBINES_RE = re.compile(
    r"combines?\s+(.+?)(?:\s+in\s+|\s+with\s+|(?<=[.!?])|$)", re.I
)


def _next_claim_id(ledger: FactLedger) -> str:
    best = 0
    for c in ledger.claims:
        m = re.match(r"^C(\d+)$", (c.claim_id or "").strip(), re.I)
        if m:
            best = max(best, int(m.group(1)))
    return f"C{best + 1:03d}"


def expand_atomic_concepts(
    ledger: FactLedger,
    *,
    subject_source_id: int | None,
    subject_markdown: str,
) -> FactLedger:
    """Split coordinated benefit lists in claim excerpts into atomic claims.

    Only expands concepts literally present in a verbatim subject sentence,
    so ACC-003 excerpt enforcement still passes.
    """
    if subject_source_id is None or not subject_markdown:
        return ledger
    statements_blob = " ".join(c.statement.lower() for c in ledger.claims if c.status == "VERIFIED")
    added = 0
    sentences = re.split(r"(?<=[.!])\s+", subject_markdown.replace("\n", " "))
    for sentence in sentences:
        m = _COMBINES_RE.search(sentence)
        if not m:
            continue
        listing = m.group(1).strip().rstrip(".")
        parts = [p.strip(" ,") for p in re.split(r",|\band\b", listing) if p.strip(" ,")]
        parts = [p for p in parts if 2 <= len(p) <= 40 and " " not in p.strip(" -")[:0]]
        if len(parts) < 2:
            continue
        excerpt = sentence.strip()
        for part in parts:
            concept = part.lower()
            if not concept or concept in statements_blob:
                continue
            if not re.search(rf"{re.escape(concept[:8])}", excerpt, re.I):
                continue
            cid = _next_claim_id(ledger)
            ledger.claims.append(
                Claim(
                    claim_id=cid,
                    statement=f"The product is described as combining {concept}.",
                    claim_type="benefit",
                    evidence=[
                        Evidence(source_id=subject_source_id, source_label="subject", excerpt=excerpt)
                    ],
                    status="VERIFIED",
                    target_location="overview",
                )
            )
            statements_blob += f" {concept}"
            added += 1
    if added:
        notes = list(ledger.enforcement_notes or [])
        notes.append(f"expanded {added} atomic benefit concept claim(s) from coordinated lists")
        ledger.enforcement_notes = notes
    return ledger


def derive_benefits_and_concerns(ledger: FactLedger) -> FactLedger:
    """Editorial layer: buyer outcomes + concerns mapped to verified claims."""
    benefits: list[BenefitDerivation] = []
    concerns: list[ConcernItem] = []
    use_cases = [c.statement for c in ledger.claims if c.status == "VERIFIED" and c.claim_type == "use_case"]
    for c in ledger.claims:
        if c.status != "VERIFIED":
            continue
        if c.claim_type in ("feature", "benefit"):
            benefits.append(
                BenefitDerivation(
                    claim_id=c.claim_id,
                    feature=c.statement,
                    buyer_outcome=c.statement,
                    applications=use_cases[:3],
                )
            )
    seen: set[str] = set()

    def add_concern(theme: str, question: str, claim_ids: list[str], source: str) -> None:
        key = theme.lower()
        if key in seen or (not claim_ids and source != "category_gap"):
            return
        seen.add(key)
        concerns.append(
            ConcernItem(
                theme=theme,
                question=question,
                subject_status="supported",
                claim_ids=claim_ids,
                source=source,
            )
        )

    by_type: dict[str, list[Claim]] = {}
    for c in ledger.claims:
        if c.status == "VERIFIED":
            by_type.setdefault(c.claim_type, []).append(c)
    blob = {c.claim_id: c.statement.lower() for c in ledger.claims if c.status == "VERIFIED"}

    def ids_matching(*needles: str) -> list[str]:
        return [cid for cid, s in blob.items() if any(n in s for n in needles)]

    add_concern("Floor damage and noise", "Will it damage my floor or be noisy in use?",
                ids_matching("floor", "noise", "wheel"), "subject_feature")
    add_concern("Low-clearance fit", "Will it fit under a low-clearance vehicle?",
                ids_matching("low-profile", "low profile", "minimum height", "min height"), "subject_feature")
    add_concern("Cold-weather operation", "Will it work reliably in cold weather?",
                ids_matching("-20", "temperature", "hydraulic oil"), "subject_feature")
    add_concern("Lifting capacity", "Is the capacity sufficient for my vehicle or load?",
                ids_matching("capacity", "lifting capacity"), "spec")
    add_concern("Warranty cover", "What warranty cover is included?",
                [c.claim_id for c in by_type.get("warranty", [])], "subject_feature")
    for item in ledger.gap_items:
        if item.kind == "category_gap":
            add_concern(item.text[:60], item.text, [], "category_gap")
            # unknown-status gaps are opportunities, keep them visible
            if concerns and concerns[-1].theme == item.text[:60]:
                concerns[-1].subject_status = "unknown"
                concerns[-1].claim_ids = []
    ledger.benefits = benefits
    # Drop unknown concerns with no question value duplication of gaps list tail handling:
    ledger.concerns = [c for c in concerns if c.claim_ids or c.source == "category_gap"]
    return ledger


_MODEL_CODE_RE = re.compile(r"\b[A-Z]{2,}\d[A-Z0-9]*\b")


def model_codes(text: str) -> set[str]:
    return {m.group(0).upper() for m in _MODEL_CODE_RE.finditer(text or "")}


def is_same_product(candidate_title: str, subject_title: str, product_name: str = "") -> bool:
    """True when a listing looks like the same product (seller/variant), not an alternative."""
    cand_codes = model_codes(candidate_title)
    subj_codes = model_codes(f"{subject_title} {product_name}")
    if cand_codes and subj_codes and cand_codes & subj_codes:
        return True
    def toks(t: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) > 2}
    cand, subj = toks(candidate_title), toks(product_name or subject_title)
    if cand and subj:
        # A distinct brand (Clarke vs SGS) is an alternative, however similar
        # the category words are. Same-product listings share the brand token.
        # Prefer subject_title for brand — product_name often starts with a
        # capacity/category word ("3 Tonne Low Profile…"), not the brand.
        brand_src = subject_title or product_name
        brand = next(iter(re.findall(r"[a-z]+", (brand_src or "").lower())), "")
        if brand and brand not in cand:
            return False
        overlap = len(cand & subj) / max(1, min(len(cand), len(subj)))
        if overlap >= 0.8:
            return True
    return False


def is_failed_scrape(title: str = "", markdown: str = "") -> bool:
    """True when a scraped page is a 404/error shell rather than a usable PDP."""
    title_l = (title or "").lower()
    md = (markdown or "").strip()
    low_head = md[:2500].lower()

    title_markers = (
        "404",
        "not found",
        "page not found",
        "doesn't exist",
        "does not exist",
        "page does not exist",
    )
    if any(m in title_l for m in title_markers):
        return True

    body_markers = ("404 not found", "page not found", "error 404", "this page does not exist")
    if any(m in low_head for m in body_markers):
        return True

    # Thin error shells (Run #22 Sealey/Draper 404 pages were ~300–1200 chars)
    if len(md) < 1500 and ("not found" in low_head or "404" in low_head):
        return True
    return False


def canonical_url(url: str) -> str:
    """Normalize a URL for dedupe: drop tracking params and trailing slash, lowercase host."""
    from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    drop = {
        "srsltid", "gclid", "fbclid", "mc_cid", "mc_eid", "ref", "ref_", "tag",
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    }
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in drop and not k.lower().startswith("utm_")
    ]
    path = (parsed.path or "").rstrip("/")
    return urlunparse(("https" if parsed.scheme in ("http", "https", "") else parsed.scheme, host, path, "", urlencode(kept), ""))


def alternative_dedupe_key(url: str, title: str = "", domain: str = "") -> str:
    """Dedupe key for alternatives.

    Prefer model-code identity across domains (e.g. BH13000) so the same jack from
    two retailers does not consume two comparison slots.
    """
    raw_codes = sorted(model_codes(title or ""), key=len)
    # Collapse prefixed code variants (BAHBH13000 -> BH13000) when a suffix code exists.
    codes: list[str] = []
    for c in raw_codes:
        if any(c != other and c.endswith(other) for other in raw_codes):
            continue
        codes.append(c)

    host = (domain or "").lower()
    if not host:
        from urllib.parse import urlparse
        host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if codes:
        # Cross-domain dedupe by model code when available.
        return f"model|{'|'.join(codes)}"
    return canonical_url(url) or f"{host}|{(title or '').lower()[:60]}"


_NON_PDP_HOSTS = (
    "pistonheads.com",
    "idealo.co.uk",
    "idealo.com",
    "pricerunner.com",
    "pricerunner.co.uk",
    "google.com",
    "google.co.uk",
    "bing.com",
    "facebook.com",
    "reddit.com",
    "youtube.com",
    "quora.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
)

_NON_PDP_PATH_MARKERS = (
    "/gassing/", "/topic.", "/thread", "/forum", "/forums/", "/discussion",
    "/list/", "/compare", "/search", "/wishlist", "/basket", "/cart",
    "/login", "/account", "/help/", "/blog/", "/news/",
)


def _host_is_non_pdp(host: str) -> bool:
    h = (host or "").lower()
    if h.startswith("www."):
        h = h[4:]
    if h in _NON_PDP_HOSTS:
        return True
    if any(h.endswith("." + blocked) for blocked in _NON_PDP_HOSTS):
        return True
    # Generic forum/community subdomains
    if h.startswith(("forums.", "forum.", "community.")):
        return True
    return False


def looks_like_pdp_url(url: str, title: str = "") -> bool:
    """True when the URL looks like a single product page, not a search/category/forum hub.

    Rejects Amazon keyword search, manufacturer category indexes, forums, and
    price-comparison list pages that polluted Runs #20/#21 alternative pools.
    """
    from urllib.parse import urlparse, parse_qs

    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower().rstrip("/")
    qkeys = {k.lower() for k in parse_qs(parsed.query)}
    title_l = (title or "").lower()

    if _host_is_non_pdp(host):
        return False

    strong_pdp = any(x in path for x in ("/dp/", "/gp/product", "/product/", "/products/", "/item/", "/p/"))
    if any(m in path for m in _NON_PDP_PATH_MARKERS) and not strong_pdp:
        return False

    if path.endswith("/s") or path.endswith("/search") or "/search/" in (path + "/"):
        return False
    if "k" in qkeys and "/dp/" not in path and "/gp/product" not in path:
        return False
    if any(k in qkeys for k in ("search", "query", "keyword", "keywords")):
        return False

    segments = [s for s in path.split("/") if s]
    if segments and segments[0] in {"c", "category", "categories", "collections", "catalog", "range", "list"}:
        return False
    if "/c/" in (path + "/") and not strong_pdp:
        return False
    if any(
        x in title_l
        for x in (
            "compare prices",
            "search results",
            "shop all",
            "recommendations",
            "price comparison",
            "best deals",
        )
    ):
        return False
    if len(segments) <= 1:
        return False

    if strong_pdp:
        return True
    # Retailer .html product pages (Halfords etc.) — not /list/…html (already rejected)
    if path.endswith(".html") or path.endswith(".htm"):
        return True
    # Manufacturer-style slug paths
    if len(segments) >= 2 and len(path) >= 24:
        return True
    return False
