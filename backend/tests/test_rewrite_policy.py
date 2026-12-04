from app.engine.baseline_sections import (
    draft_section_plaintext,
    extract_baseline_sections,
    normalize_compare_plaintext,
)
from app.engine.change_report import assemble_change_report
from app.engine.rewrite_policy import apply_baseline_fallbacks, resolve_rewrite_policy
from app.models.schemas import BaselineSections, FaqOut, FeatureItem, PdpDraft, SpecRow, TextBlock


def test_resolve_defaults_to_medium():
    resolved = resolve_rewrite_policy(None)
    assert resolved.default == "medium"
    assert resolved.title == "medium"
    assert resolved.overview == "medium"
    assert resolved.features == "medium"
    assert resolved.specifications == "medium"


def test_section_overrides_including_title():
    resolved = resolve_rewrite_policy(
        {"default": "medium", "title": "light", "overview": "heavy", "features": "light"}
    )
    assert resolved.title == "light"
    assert resolved.overview == "heavy"
    assert resolved.features == "light"
    assert resolved.specifications == "medium"


def test_extract_baseline_sections_from_fixture_markdown():
    md = """# SGS 3 Ton Low Profile Trolley Jack

The SGS 3 Ton Low Profile Trolley Jack is designed for vehicles with limited ground clearance.

## Specifications
- Capacity: 3 tonne
- Minimum height: 85mm

## Features
- Low profile design
- Quick-lift pump
"""
    sections = extract_baseline_sections(title="SGS 3 Ton Low Profile Trolley Jack", markdown=md)
    assert "limited ground clearance" in sections.overview_text
    assert "Capacity: 3 tonne" in sections.specifications_text
    assert "Low profile design" in sections.features_text
    assert sections.title == "SGS 3 Ton Low Profile Trolley Jack"


def test_extract_inline_key_features_label_from_description():
    """SGS-style pages put **Key Features:** inside ### Description, not a ## heading."""
    md = """# SGS 3 Tonne Low Profile Trolley Jack

### Technical Details

| Brand | SGS |
| Capacity | 3 |

### Description

Designed for heavy-duty applications, this trolley jack combines power and durability.

**Key Features:**

- **3-Tonne Lifting Capacity:** Handles heavy loads with ease.
- **Low Profile Design:** Fits under low-clearance vehicles.
- **Double Pump:** Quickly and easily raise heavy loads.

### Insurance

Protect this product for just £6.08 per year.
"""
    sections = extract_baseline_sections(title="SGS 3 Tonne Low Profile Trolley Jack", markdown=md)
    assert "heavy-duty applications" in sections.overview_text
    assert "Key Features" not in sections.overview_text
    assert "3-Tonne Lifting Capacity" in sections.features_text
    assert "Double Pump" in sections.features_text
    assert "Protect this product" not in sections.features_text
    assert "Capacity | 3" in sections.specifications_text or "Capacity" in sections.specifications_text
    # Features baseline should be usable (no heavy fallback)
    requested = resolve_rewrite_policy({"default": "light"})
    effective, fallbacks = apply_baseline_fallbacks(requested, sections)
    assert effective.features == "light"
    assert all(f.section != "features" for f in fallbacks)


def test_extract_features_and_benefits_plain_label():
    md = """Product overview prose here.

Features and Benefits:

- Quick start
- Long runtime
"""
    sections = extract_baseline_sections(title="Saw", markdown=md)
    assert "overview prose" in sections.overview_text
    assert "Quick start" in sections.features_text
    assert "Long runtime" in sections.features_text


def test_merge_subject_spec_claims_fills_colour_ean_material():
    from app.engine.subject_specs import merge_subject_spec_claims, parse_spec_table_rows
    from app.engine.validators import enforce_fact_excerpts, excerpt_supported
    from app.models.schemas import Claim, Evidence, FactLedger

    md = """### Technical Details

| Brand | SGS |
| --- | --- |
| Colour | Blue |
| EAN | 5055462786851 |
| Material | Aluminium |
| Capacity | 3 |
"""
    rows = parse_spec_table_rows(md)
    assert {r["attribute"] for r in rows} >= {"Colour", "EAN", "Material", "Brand"}

    ledger = FactLedger(
        claims=[
            Claim(
                claim_id="C001",
                statement="The listed Brand is SGS.",
                claim_type="spec",
                evidence=[Evidence(source_id=1, source_label="subject", excerpt="| Brand | SGS |")],
                status="VERIFIED",
                target_location="specifications",
            )
        ]
    )
    merged = merge_subject_spec_claims(
        ledger, subject_source_id=1, subject_markdown=md
    )
    statements = " ".join(c.statement for c in merged.claims)
    assert "Colour" in statements and "Blue" in statements
    assert "EAN" in statements
    assert "Material" in statements and "Aluminium" in statements
    enforced = enforce_fact_excerpts(merged, {1: md})
    assert enforced.verified_count >= 4
    for c in enforced.claims:
        if c.status == "VERIFIED":
            assert all(excerpt_supported(ev.excerpt, md) for ev in c.evidence)


def test_omitted_baseline_specs_flagged():
    from app.engine.change_report import assemble_change_report
    from app.engine.rewrite_policy import resolve_rewrite_policy
    from app.models.schemas import BaselineSections, FactLedger, PdpDraft, SpecRow, TextBlock

    baseline = BaselineSections(
        title="Saw",
        overview_text="A saw.",
        features_text="- Sharp chain",
        specifications_text="Brand: SGS\nColour: Blue\nEAN: 123\nMaterial: Aluminium\nWarranty: 1 year",
    )
    draft = PdpDraft(
        title="Saw",
        overview=[TextBlock(text="A saw.", claim_ids=["C1"])],
        specifications=[
            SpecRow(attribute="Brand", value="SGS", claim_ids=["C1"]),
            SpecRow(attribute="Warranty", value="1 year", claim_ids=["C2"]),
        ],
    )
    report = assemble_change_report(
        effective=resolve_rewrite_policy({"default": "light"}),
        baseline=baseline,
        draft=draft,
        ledger=FactLedger(),
    )
    attrs = {o.attribute for o in report.omitted_unverified}
    assert "Colour" in attrs and "EAN" in attrs and "Material" in attrs
    assert all(o.reason == "no_verified_claim" for o in report.omitted_unverified if o.attribute in attrs)


def test_normalize_compare_plaintext_features_and_specs():
    features_md = """
- **3-Tonnne Lifting Capacity:** Handles heavy loads with ease.
- **Low Profile Design:** Fits under low-clearance vehicles.

**Perfect for:**

- **Automotive Repair:** Lift cars, trucks, and SUVs.
"""
    norm = normalize_compare_plaintext(features_md, section="features")
    assert "**" not in norm
    assert "- 3-Tonnne Lifting Capacity — Handles heavy loads with ease." in norm
    assert "- Low Profile Design — Fits under low-clearance vehicles." in norm
    assert "Perfect for" in norm
    assert "- Automotive Repair — Lift cars, trucks, and SUVs." in norm
    # Blank line between feature items (baseline readability)
    assert "\n\n- Low Profile Design" in norm
    assert "\n\nPerfect for" in norm
    assert "\n\n- Automotive Repair" in norm

    specs_md = """
| Brand | SGS |
| --- | --- |
| Capacity | 3 |
| Colour | Black |
"""
    specs = normalize_compare_plaintext(specs_md, section="specifications")
    assert "Brand: SGS" in specs
    assert "Capacity: 3" in specs
    assert "|" not in specs


def test_missing_baseline_sections_default_to_heavy():
    requested = resolve_rewrite_policy(
        {"default": "light", "title": "medium", "overview": "light", "features": "light"}
    )
    baseline = BaselineSections(
        title="SGS Jack",
        overview_text="A trolley jack for low clearance vehicles.",
        features_text="",
        specifications_text="",
        raw_excerpt="A trolley jack for low clearance vehicles.",
    )
    effective, fallbacks = apply_baseline_fallbacks(requested, baseline)
    assert effective.title == "medium"
    assert effective.overview == "light"
    assert effective.features == "heavy"
    assert effective.specifications == "heavy"
    assert {f.section for f in fallbacks} == {"features", "specifications"}
    assert all(f.requested == "light" and f.effective == "heavy" for f in fallbacks)


def test_change_report_marks_new_faqs_as_added():
    baseline = extract_baseline_sections(
        title="SGS Jack",
        markdown="## Overview\nA trolley jack.\n\n## Features\n- Steel chassis\n",
    )
    draft = PdpDraft(
        title="SGS 3 Ton Jack",
        overview=[TextBlock(text="A trolley jack.", claim_ids=["C1"])],
        features=[FeatureItem(feature="Steel chassis", benefit="Durable frame.", claim_ids=["C2"])],
        specifications=[SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C3"])],
        faqs=[FaqOut(question="What is the capacity?", answer="3 tonne.", claim_ids=["C3"])],
    )
    requested = resolve_rewrite_policy({"default": "light"})
    effective, fallbacks = apply_baseline_fallbacks(requested, baseline)
    report = assemble_change_report(
        effective=effective,
        baseline=baseline,
        draft=draft,
        requested=requested,
        fallbacks=fallbacks,
    )
    assert any(s.section == "faqs" for s in report.sections)
    assert any(c.section == "faqs" and c.category == "added_from_evidence" for c in report.changes)
    assert draft_section_plaintext(draft, "title") == "SGS 3 Ton Jack"
    # Specs missing from baseline → flagged fallback to heavy
    assert any(f.section == "specifications" for f in report.fallbacks)
    spec_diff = next(s for s in report.sections if s.section == "specifications")
    assert spec_diff.baseline_unavailable is True
    assert spec_diff.intensity == "heavy"
    assert spec_diff.requested_intensity == "light"
