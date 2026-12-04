"""Run #20 regression cases — apostrophe attrs, industrial use-case, PDP URL filter, CMP restore."""
from app.engine.comparison import drop_incomplete_comparison_rows
from app.engine.insights import looks_like_pdp_url
from app.engine.rules import load_client_rules
from app.engine.subject_specs import canonical_attribute, classify_baseline_specs, _draft_has_attr
from app.engine.validators import ValidationContext, apply_banned_terms_to_draft, run_code_validators
from app.models.schemas import (
    Claim,
    ComparisonRow,
    ComparisonTable,
    Evidence,
    FactLedger,
    FeatureItem,
    PdpDraft,
    SpecRow,
    TextBlock,
)


def test_curly_apostrophe_saddle_matches_jacks():
    curly = "Jack’s Saddle Diameter (mm)"  # U+2019
    ascii_apos = "Jack's Saddle Diameter (mm)"
    plain = "Jacks Saddle Diameter (mm)"
    assert canonical_attribute(curly) == "saddle diameter"
    assert canonical_attribute(ascii_apos) == "saddle diameter"
    assert canonical_attribute(plain) == "saddle diameter"
    assert _draft_has_attr([curly], plain)
    assert _draft_has_attr([curly], "Saddle")

    baseline = """Jacks Saddle Diameter (mm): 110.0
- Saddle: 110mm
"""
    ledger = FactLedger(
        claims=[
            Claim(
                claim_id="C007",
                statement="Jacks Saddle Diameter 110",
                claim_type="spec",
                evidence=[Evidence(source_id=1, source_label="s", excerpt="| Jacks Saddle Diameter (mm) | 110.0 |")],
                status="VERIFIED",
            )
        ]
    )
    omitted, consolidated = classify_baseline_specs(
        baseline_specs_text=baseline,
        draft_attributes=[curly],
        ledger=ledger,
    )
    assert not any("addle" in (o.get("attribute") or "") for o in omitted)
    assert any("addle" in (c.get("attribute") or "").lower() for c in consolidated)


def test_industrial_equipment_not_banned():
    pack = load_client_rules("sgs-engineering")
    sty = next(r for r in pack.rules if r.rule_id == "STY-002")
    banned = list(sty.params.get("banned_terms") or [])
    assert "industrial" not in [t.lower() for t in banned]
    assert "industrial-grade" in [t.lower() for t in banned]

    draft = PdpDraft(
        title="SGS 3 Tonne Jack",
        overview=[TextBlock(text="Support industrial equipment and machinery.", claim_ids=["C1"])],
        features=[
            FeatureItem(
                feature="Commercial applications",
                benefit="Support industrial equipment and machinery with confidence.",
                claim_ids=["C1"],
            )
        ],
        specifications=[SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C1"])],
    )
    fixed, changes = apply_banned_terms_to_draft(draft, banned)
    assert not any("industrial" in c.lower() and "grade" not in c.lower() for c in changes)
    assert "industrial equipment" in fixed.overview[0].text.lower()
    assert "industrial equipment" in fixed.features[0].benefit.lower()

    # industrial-grade still stripped
    hype = PdpDraft(
        title="Industrial-grade jack",
        overview=[TextBlock(text="An industrial-grade tool.", claim_ids=["C1"])],
        features=[],
        specifications=[],
    )
    _, hype_changes = apply_banned_terms_to_draft(hype, banned)
    assert any("industrial-grade" in c.lower() for c in hype_changes)


def test_looks_like_pdp_url_filters_hubs():
    assert not looks_like_pdp_url(
        "https://www.amazon.co.uk/3-ton-trolley-jack-low-profile/s?k=3+ton+trolley+jack+low+profile"
    )
    assert not looks_like_pdp_url(
        "https://www.sealey.co.uk/c/workshop-tools-equipment/jacking-lifting/trolley-jacks/low-profile-trolley-jacks/"
    )
    assert not looks_like_pdp_url(
        "https://www.pistonheads.com/gassing/topic.asp?t=1",
        "Recommendations",
    )
    assert looks_like_pdp_url(
        "https://www.halfords.com/tools/garage-workshop/axle-stands-trolley-jacks/"
        "halfords-advanced-3-tonne-low-profile-trolley-jack-260531.html"
    )
    assert looks_like_pdp_url("https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/")
    assert looks_like_pdp_url(
        "https://www.amazon.co.uk/SGS-Engineering-Profile-Garage-Trolley/dp/B00GLASH12"
    )


def test_drop_incomplete_keeps_complete_comparison():
    cmp = ComparisonTable(
        columns=["This product", "Alt A", "Alt B"],
        rows=[
            ComparisonRow(
                dimension="Capacity",
                values=["3 tonne", "3 tonne", "2.5 tonne"],
            ),
            ComparisonRow(
                dimension="Min height",
                values=["80 mm", "85 mm", ""],
            ),
        ],
        choose_if=["Pick this for low clearance."],
        claim_ids=["C1"],
    )
    cleaned, dropped = drop_incomplete_comparison_rows(cmp)
    assert cleaned is not None
    assert len(cleaned.rows) == 1
    assert cleaned.rows[0].dimension == "Capacity"
    assert dropped == 1


def test_cmp001_pass_when_eligible_table_present():
    pack = load_client_rules("sgs-engineering")
    draft = PdpDraft(
        title="SGS 3 Tonne Low Profile Trolley Jack",
        overview=[TextBlock(text="A low-profile trolley jack.", claim_ids=["C1"])],
        features=[FeatureItem(feature="Low profile", benefit="Fits lowered cars.", claim_ids=["C1"])],
        specifications=[SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C1"])],
        comparison=ComparisonTable(
            columns=["This product", "Halfords", "Rocwood", "Hawkparts"],
            rows=[
                ComparisonRow(
                    dimension="Capacity",
                    values=["3 tonne", "3 tonne", "3 tonne", "3 tonne"],
                )
            ],
            choose_if=[
                "Choose this for the SGS kit and warranty.",
                "Choose Halfords for high-street pickup.",
                "Choose Rocwood for a budget alternative.",
                "Choose Hawkparts for online delivery.",
            ],
            claim_ids=["C1"],
        ),
    )
    ledger = FactLedger(
        claims=[
            Claim(
                claim_id="C1",
                statement="3 tonne capacity",
                claim_type="spec",
                evidence=[Evidence(source_id=1, source_label="s", excerpt="3 tonne")],
                status="VERIFIED",
            )
        ]
    )
    outcome = run_code_validators(
        pack,
        ValidationContext(
            draft=draft,
            ledger=ledger,
            source_texts={1: "3 tonne"},
            alternative_count=3,
            comparison_eligible=True,
        ),
        stage="qc",
        apply_fixes=False,
    )
    cmp = next(r for r in outcome.results if r.rule_id == "CMP-001")
    assert cmp.status == "PASS"
