"""Run #5 regression cases (SGS 3 Tonne Low Profile Trolley Jack, light rewrite).

Each test mirrors a colleague-feedback failure from production Run #5 using
synthetic data shaped like that run — no live services required.
"""
from app.engine.change_report import assemble_change_report
from app.engine.comparison import suitable_alternatives
from app.engine.insights import (
    classify_gaps,
    expand_atomic_concepts,
    is_same_product,
)
from app.engine.retention import audit_retention, unjustified_deletions
from app.engine.rewrite_policy import resolve_rewrite_policy
from app.engine.rules import load_client_rules
from app.engine.subject_specs import canonical_attribute, classify_baseline_specs, parse_spec_rows
from app.engine.validators import ValidationContext, run_code_validators
from app.models.schemas import (
    BaselineSections,
    Claim,
    Evidence,
    FactLedger,
    FeatureItem,
    FaqOut,
    PdpDraft,
    SpecRow,
    TextBlock,
)

RUN5_BASELINE_SPECS = """Brand: SGS
Capacity: 3
Colour: Black
Max Height: 500
Min Height: 80
Jacks Saddle Diameter (mm): 110.0

- Saddle: 110mm
- Maximum Height: 500mm
- Minimum Height: 80mm
"""


def _run5_draft(**kwargs) -> PdpDraft:
    data = dict(
        title="SGS 3 Tonne Low Profile Trolley Jack STJ3LP",
        overview=[
            TextBlock(
                text="Designed for heavy-duty applications, this trolley jack combines power, "
                "manoeuvrability, and durability in a compact and portable package.",
                claim_ids=["C024"],
            )
        ],
        features=[
            FeatureItem(
                feature="High-Quality Nylon Wheels",
                benefit="The nylon wheels protect workshop floors from damage and reduce noise.",
                claim_ids=["C021"],
            )
        ],
        specifications=[
            SpecRow(attribute="Max Height", value="500 mm", claim_ids=["C009"]),
            SpecRow(attribute="Min Height", value="80 mm", claim_ids=["C010"]),
            SpecRow(attribute="Jacks Saddle Diameter", value="110.0 mm", claim_ids=["C007"]),
        ],
        faqs=[
            FaqOut(question="Will it fit under low-clearance vehicles?", answer="Yes, 80 mm min.", claim_ids=["C010"]),
            FaqOut(question="Will the trolley jack damage my garage floor?", answer="Nylon wheels protect floors.", claim_ids=["C021"]),
            FaqOut(question="What warranty does it come with?", answer="2-year warranty.", claim_ids=["C016"]),
        ],
    )
    data.update(kwargs)
    return PdpDraft(**data)


def _run5_ledger() -> FactLedger:
    return FactLedger(
        claims=[
            Claim(claim_id="C021", statement="High-quality nylon wheels protect workshop floors from damage and reduce noise.",
                  claim_type="feature", evidence=[Evidence(source_id=1, source_label="s", excerpt="- **High-Quality Nylon Wheels:** Protect workshop floors")], status="VERIFIED"),
            Claim(claim_id="C024", statement="The trolley jack is designed for heavy-duty applications and described as compact and portable.",
                  claim_type="benefit", evidence=[Evidence(source_id=1, source_label="s", excerpt="combines power, manoeuvrability, and durability in a compact and portable package")], status="VERIFIED"),
        ],
        verified_count=2,
    )


# --- Change report: max/min/saddle are consolidated, not omitted -----------------

def test_canonical_attribute_aliases():
    assert canonical_attribute("Maximum Height") == canonical_attribute("Max Height")
    assert canonical_attribute("Minimum Height") == canonical_attribute("Min Height")
    assert canonical_attribute("- Saddle") == canonical_attribute("Jacks Saddle Diameter (mm)")
    assert canonical_attribute("**Maximum Height:**") == "max height"


def test_run5_specs_not_reported_omitted():
    omitted, consolidated = classify_baseline_specs(
        baseline_specs_text=RUN5_BASELINE_SPECS,
        draft_attributes=["Max Height", "Min Height", "Jacks Saddle Diameter", "Brand", "Capacity", "Colour"],
        ledger=_run5_ledger(),
        draft_text="Max Height: 500 mm\nMin Height: 80 mm",
    )
    omitted_attrs = {o["attribute"] for o in omitted}
    assert not any("Height" in a or "Saddle" in a for a in omitted_attrs), omitted
    assert consolidated, "duplicate Maximum/Minimum/Saddle rows should be classified consolidated"


def test_parse_spec_rows_dedupes_alias_duplicates():
    rows = parse_spec_rows(RUN5_BASELINE_SPECS)
    keys = {(canonical_attribute(r["attribute"]), r["value"].replace("mm", "").strip()) for r in rows}
    assert len([r for r in rows if canonical_attribute(r["attribute"]) == "max height"]) == 1
    assert len([r for r in rows if canonical_attribute(r["attribute"]) == "saddle diameter"]) == 1


# --- Retention: manoeuvrability + high-quality -----------------------------------

def _run5_baseline() -> BaselineSections:
    return BaselineSections(
        title="SGS 3 Tonne Low Profile Trolley Jack",
        overview_text="Designed for heavy-duty applications, this trolley jack combines power, manoeuvrability, and durability in a compact and portable package.",
        features_text="- **High-Quality Nylon Wheels:** Protect workshop floors from damage and reduce noise.",
        specifications_text=RUN5_BASELINE_SPECS,
    )


def test_retention_passes_when_concepts_kept():
    items = audit_retention(
        baseline=_run5_baseline(), draft=_run5_draft(),
        effective=resolve_rewrite_policy({"default": "light"}), ledger=_run5_ledger(),
    )
    assert not unjustified_deletions(items), items


def test_retention_flags_run5_losses():
    draft = _run5_draft(
        overview=[TextBlock(text="The jack is designed for heavy-duty applications in a compact, portable format.", claim_ids=["C024"])],
        features=[FeatureItem(feature="Nylon wheels", benefit="The nylon wheels protect workshop floors from damage and reduce noise.", claim_ids=["C021"])],
    )
    items = audit_retention(
        baseline=_run5_baseline(), draft=draft,
        effective=resolve_rewrite_policy({"default": "light"}), ledger=_run5_ledger(),
    )
    bad = {(i.section, i.concept) for i in unjustified_deletions(items)}
    assert any("manoeuvr" in c for _, c in bad), bad
    assert any("high" in c for _, c in bad), bad


def test_ret001_validator_fails_on_run5_losses():
    pack = load_client_rules("sgs-engineering")
    draft = _run5_draft(
        overview=[TextBlock(text="The jack is designed for heavy-duty applications in a compact, portable format.", claim_ids=["C024"])],
        features=[FeatureItem(feature="Nylon wheels", benefit="The nylon wheels protect workshop floors from damage and reduce noise.", claim_ids=["C021"])],
    )
    out = run_code_validators(
        pack,
        ValidationContext(draft=draft, ledger=_run5_ledger(), baseline=_run5_baseline(),
                          effective_policy=resolve_rewrite_policy({"default": "light"})),
        apply_fixes=True,
    )
    by_id = {r.rule_id: r for r in out.results}
    assert by_id["RET-001"].status == "FAIL"
    assert "manoeuvr" in by_id["RET-001"].evidence


# --- Atomic concepts: C024-style bundled sentence ---------------------------------

def test_expand_atomic_concepts_splits_combines_list():
    ledger = _run5_ledger()
    md = "Designed for heavy-duty applications, this trolley jack combines power, manoeuvrability, and durability in a compact and portable package."
    out = expand_atomic_concepts(ledger, subject_source_id=1, subject_markdown=md)
    statements = " ".join(c.statement.lower() for c in out.claims)
    assert "manoeuvrability" in statements
    assert any(c.claim_type == "benefit" and "manoeuvrability" in c.statement.lower() for c in out.claims)


# --- Gap taxonomy: variant differences are not GEO gaps ---------------------------

def test_variant_gaps_classified_out_of_geo_scope():
    ledger = FactLedger(
        gaps=[
            "A competitor listing for a different SGS jack/set describes long reach; the subject page does not specify reach.",
            "Distinct alternatives state the saddle diameter in specifications; the subject buries it in prose.",
        ]
    )
    out = classify_gaps(ledger)
    assert len(out.gap_items) == 2
    assert out.gap_items[0].kind == "variant_difference"
    # Only the true category gap remains actionable for GEO-001
    assert out.gaps == [out.gap_items[1].text]


def test_geo_accepts_documented_not_verified_response():
    pack = load_client_rules("sgs-engineering")
    gap = "Competitor pages state the handle length in the overview; the subject lists it only in specifications."
    draft = _run5_draft(gaps_addressed=[f"G001: not addressed — not verified for this product (handle length)"])
    out = run_code_validators(
        pack, ValidationContext(draft=draft, ledger=_run5_ledger(), gaps=[gap]), apply_fixes=True
    )
    by_id = {r.rule_id: r for r in out.results}
    assert by_id["GEO-001"].status in ("PASS", "FLAG")
    # exact-string-only matching would FLAG; documented response must soften it
    if by_id["GEO-001"].status == "FLAG":
        # shared-token fallback requires >=2 shared tokens; handle+length present
        assert False, by_id["GEO-001"].evidence


# --- Comparison: same-product sellers are not alternatives ------------------------

def test_is_same_product_detects_seller_listings():
    assert is_same_product(
        "SGS 3 Tonne Low Profile Heavy Duty Trolley Jack, Long Reach : Amazon.co.uk",
        "SGS 3 Tonne Low Profile Trolley Jack - SGS",
        "SGS 3 Tonne Low Profile Trolley Jack",
    )
    assert not is_same_product(
        "Clarke CTJ3000LP 3 Tonne Low Profile Trolley Jack",
        "SGS 3 Tonne Low Profile Trolley Jack - SGS",
        "SGS 3 Tonne Low Profile Trolley Jack",
    )


def test_suitable_alternatives_use_extracted_spec_rows():
    ledger = FactLedger(
        claims=[
            Claim(claim_id="S1", statement="Capacity is 3 tonne, minimum height 80mm",
                  claim_type="spec", evidence=[Evidence(source_id=1, source_label="subject", excerpt="Capacity 3 tonne min 80mm")], status="VERIFIED"),
        ]
    )
    alts = [
        {"source_id": 9, "title": "Other Jack", "label": "Other Jack",
         "spec_texts": ["Capacity: 3 tonne", "Min Height: 90 mm", "Material: Steel"]},
        {"source_id": 10, "title": "Weak Jack", "label": "Weak Jack", "spec_texts": ["Colour: Red"]},
    ]
    suitable = suitable_alternatives(ledger=ledger, alternatives=alts, subject_source_id=1, min_overlap=2)
    assert [a["source_id"] for a in suitable] == [9]


# --- FAQ / benefits / site benefits ----------------------------------------------

def test_faq002_flags_saddle_diameter_question():
    pack = load_client_rules("sgs-engineering")
    draft = _run5_draft(faqs=[
        FaqOut(question="What is the saddle diameter?", answer="110 mm.", claim_ids=["C007"]),
        FaqOut(question="Will it fit under low-clearance vehicles?", answer="Yes.", claim_ids=["C010"]),
        FaqOut(question="What warranty does it come with?", answer="2 years.", claim_ids=["C016"]),
    ])
    out = run_code_validators(pack, ValidationContext(draft=draft, ledger=_run5_ledger()), apply_fixes=True)
    by_id = {r.rule_id: r for r in out.results}
    assert by_id["FAQ-002"].status == "FLAG"


def test_ben001_flags_tautological_benefit():
    pack = load_client_rules("sgs-engineering")
    draft = _run5_draft(features=[
        FeatureItem(feature="3-tonne lifting capacity", benefit="The trolley jack has a 3-tonne lifting capacity.", claim_ids=["C021"]),
        FeatureItem(feature="Nylon wheels", benefit="The nylon wheels protect workshop floors from damage and reduce noise.", claim_ids=["C021"]),
    ])
    out = run_code_validators(pack, ValidationContext(draft=draft, ledger=_run5_ledger()), apply_fixes=True)
    by_id = {r.rule_id: r for r in out.results}
    assert by_id["BEN-001"].status == "FLAG"
    assert "0" in by_id["BEN-001"].evidence


def test_clt001_accepts_approved_site_benefits():
    pack = load_client_rules("sgs-engineering")
    draft = _run5_draft(site_benefits=[TextBlock(text="UK customer support", policy_refs=["CLT-001"])])
    out = run_code_validators(pack, ValidationContext(draft=draft, ledger=_run5_ledger()), apply_fixes=True)
    by_id = {r.rule_id: r for r in out.results}
    assert by_id["CLT-001"].status == "PASS"


def test_change_report_run5_summary_mentions_consolidation_not_omission():
    baseline = _run5_baseline()
    draft = _run5_draft(specifications=[
        SpecRow(attribute="Brand", value="SGS", claim_ids=["C001"]),
        SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C002"]),
        SpecRow(attribute="Colour", value="Black", claim_ids=["C003"]),
        SpecRow(attribute="Max Height", value="500 mm", claim_ids=["C009"]),
        SpecRow(attribute="Min Height", value="80 mm", claim_ids=["C010"]),
        SpecRow(attribute="Jacks Saddle Diameter", value="110.0 mm", claim_ids=["C007"]),
    ])
    report = assemble_change_report(
        effective=resolve_rewrite_policy({"default": "light"}),
        baseline=baseline, draft=draft, ledger=_run5_ledger(),
    )
    assert not report.omitted_unverified, report.omitted_unverified
    assert report.consolidated_baseline
    assert "Consolidated" in report.summary
