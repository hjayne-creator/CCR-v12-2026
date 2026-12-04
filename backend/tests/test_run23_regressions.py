"""Run #23 regressions: excerpt markdown match, labels, spec dedupe, FAQ-002, choose_if."""
from app.engine.comparison import brand_model_label
from app.pipeline.stages import _ensure_perfect_for_heading
from app.engine.rules import load_client_rules
from app.engine.subject_specs import dedupe_draft_specifications
from app.engine.validators import (
    ValidationContext,
    excerpt_supported,
    run_code_validators,
)
from app.models.schemas import (
    ComparisonRow,
    ComparisonTable,
    FactLedger,
    FaqOut,
    FeatureItem,
    PdpDraft,
    SpecRow,
    TextBlock,
)


def test_excerpt_supported_strips_markdown_bold():
    src = (
        "**Perfect for:**\n\n"
        "- **Automotive Repair:** Lift cars, trucks, and SUVs.\n\n"
        "- **Commercial Applications:** Support industrial equipment and machinery.\n\n"
        "- **3-Tonnne Lifting Capacity:** Handles heavy loads with ease.\n"
    )
    assert excerpt_supported(
        "Automotive Repair: Lift cars, trucks, and SUVs.", src
    )
    assert excerpt_supported(
        "Commercial Applications: Support industrial equipment and machinery.", src
    )
    assert excerpt_supported(
        "3-Tonnne Lifting Capacity: Handles heavy loads with ease.", src
    )


def test_brand_model_label_keeps_low_profile_and_brand():
    assert "Low" in brand_model_label(
        "SGS 3 Tonne Low Profile Trolley Jack - SGS", brand_hints=["SGS"]
    )
    label = brand_model_label(
        "3 Tonne Low Profile Hydraulic Trolley Jack | Hawk Parts",
        domain="hawkparts.co.uk",
    )
    assert "Hawk" in label or "hawk" in label.lower()
    assert "Low" in label


def test_dedupe_draft_piston_rows():
    draft = PdpDraft(
        title="Jack",
        overview=[],
        features=[],
        specifications=[
            SpecRow(attribute="H - Piston Rod Diameter (mm)", value="30.0", claim_ids=["C1"]),
            SpecRow(attribute="Piston Rod Diameter (mm)", value="30.0", claim_ids=["C2"]),
            SpecRow(attribute="Jacks Saddle Diameter (mm)", value="110.0", claim_ids=["C3"]),
            SpecRow(attribute="Saddle", value="110 mm", claim_ids=["C3"]),
        ],
    )
    notes = dedupe_draft_specifications(draft)
    assert notes
    attrs = [s.attribute for s in draft.specifications]
    assert len([a for a in attrs if "iston" in a.lower()]) == 1
    assert len([a for a in attrs if "addle" in a.lower()]) == 1
    assert not any(a.lower().startswith("h -") for a in attrs)


def test_faq002_flags_double_pump_restatement():
    pack = load_client_rules("sgs-engineering")
    draft = PdpDraft(
        title="SGS 3 Tonne Low Profile Trolley Jack STJ3LP",
        overview=[TextBlock(text="A jack.", claim_ids=["C1"])],
        features=[FeatureItem(feature="Double Pump", benefit="Raises loads quickly.", claim_ids=["C1"])],
        specifications=[SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C1"])],
        faqs=[
            FaqOut(
                question="Will it fit under a low-clearance vehicle?",
                answer="Yes, 80 mm min height.",
                claim_ids=["C1"],
            ),
            FaqOut(
                question="Is the STJ3LP a double-pump trolley jack?",
                answer="Yes, it is a double pump model.",
                claim_ids=["C1"],
            ),
            FaqOut(
                question="What warranty does it come with?",
                answer="2 year warranty.",
                claim_ids=["C1"],
            ),
        ],
    )
    out = run_code_validators(
        pack,
        ValidationContext(draft=draft, ledger=FactLedger(claims=[]), comparison_eligible=False),
        stage="qc",
        apply_fixes=False,
    )
    faq2 = next(r for r in out.results if r.rule_id == "FAQ-002")
    assert faq2.status == "FLAG"


def test_cmp001_flags_missing_choose_if():
    pack = load_client_rules("sgs-engineering")
    draft = PdpDraft(
        title="SGS Jack",
        overview=[TextBlock(text="A jack.", claim_ids=["C1"])],
        features=[FeatureItem(feature="Low profile", benefit="Fits low cars.", claim_ids=["C1"])],
        specifications=[SpecRow(attribute="Capacity", value="3 tonne", claim_ids=["C1"])],
        comparison=ComparisonTable(
            columns=["SGS", "Halfords", "Rocwood"],
            rows=[
                ComparisonRow(
                    dimension="Capacity",
                    values=["3 tonne", "3 tonne", "3 tonne"],
                )
            ],
            choose_if=[],
        ),
    )
    out = run_code_validators(
        pack,
        ValidationContext(
            draft=draft,
            alternative_count=2,
            comparison_eligible=True,
        ),
        stage="qc",
        apply_fixes=False,
    )
    cmp = next(r for r in out.results if r.rule_id == "CMP-001")
    # min_alternatives may be 2 — table has 2 alts
    assert cmp.status == "FLAG"
    assert "choose_if" in (cmp.evidence or "").lower()



def test_perfect_for_heading_inserted_for_use_cases():
    draft = PdpDraft(
        title="SGS Jack",
        overview=[],
        features=[
            FeatureItem(feature="3-Tonne Lifting Capacity", benefit="Handles heavy loads.", claim_ids=["C1"]),
            FeatureItem(feature="Automotive repair", benefit="Lifts cars, trucks and SUVs.", claim_ids=["C2"]),
            FeatureItem(feature="Commercial applications", benefit="Supports industrial equipment and machinery.", claim_ids=["C3"]),
            FeatureItem(feature="DIY projects", benefit="Handles heavy objects around your home or garage.", claim_ids=["C4"]),
        ],
        specifications=[],
    )
    _ensure_perfect_for_heading(draft)
    assert draft.features[1].feature.startswith("Perfect for")
    assert "Automotive repair" in draft.features[1].benefit
