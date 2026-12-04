"""Alternative-pool quality: PDP filter, URL dedupe, exact-seller gating helpers."""
from app.engine.insights import (
    alternative_dedupe_key,
    canonical_url,
    is_same_product,
    looks_like_pdp_url,
)
from app.engine.comparison import suitable_alternatives
from app.engine.subject_specs import parse_spec_rows
from app.models.schemas import Claim, Evidence, FactLedger


def test_rejects_forum_and_list_hubs():
    assert not looks_like_pdp_url(
        "https://www.pistonheads.com/gassing/topic.asp?h=0&f=220&t=1881847",
        "Low Profile 3 Ton Trolley Jack Recommendations",
    )
    assert not looks_like_pdp_url(
        "https://www.idealo.co.uk/list/124306539/3-ton-low-profile-trolley-jack.html",
        "3 TON Low Profile Trolley Jack",
    )
    assert not looks_like_pdp_url(
        "https://www.pricerunner.com/pl/636-3425058216/Car-Care-Vehicle-Accessories/"
        "SGS-3-Tonne-Low-Profile-Trolley-Jack-Set-Compare-Prices",
        "Compare Prices",
    )
    assert not looks_like_pdp_url(
        "https://www.amazon.co.uk/3-ton-trolley-jack-low-profile/s?k=3+ton+trolley+jack"
    )
    assert not looks_like_pdp_url(
        "https://www.sealey.co.uk/c/workshop-tools-equipment/jacking-lifting/trolley-jacks/"
    )


def test_accepts_manufacturer_style_pdps():
    # Representative manufacturer / retailer PDP shapes (Draper / Sealey / Bahco class)
    assert looks_like_pdp_url(
        "https://www.drapertools.com/product/draper-expert-3-tonne-low-profile-trolley-jack-24271",
        "Draper Expert 24271 3 Tonne Low Profile Trolley Jack",
    )
    assert looks_like_pdp_url(
        "https://www.sealey.co.uk/product/3000ser-3tonne-low-profile-trolley-jack",
        "Sealey 3000SER 3tonne Low Profile Trolley Jack",
    )
    assert looks_like_pdp_url(
        "https://www.bahco.com/products/bh13000-3-tonne-low-profile-trolley-jack",
        "Bahco BH13000 3 Tonne Low Profile Trolley Jack",
    )
    assert looks_like_pdp_url(
        "https://www.halfords.com/tools/garage-workshop/axle-stands-trolley-jacks/"
        "halfords-advanced-3-tonne-low-profile-trolley-jack-260531.html"
    )
    assert looks_like_pdp_url("https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/")
    assert looks_like_pdp_url(
        "https://www.amazon.co.uk/SGS-Engineering-Profile-Garage-Trolley/dp/B00GLASH12"
    )


def test_canonical_url_strips_tracking():
    a = canonical_url(
        "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=AY6E960kzmObmYv"
    )
    b = canonical_url(
        "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=AY6E963cdfHk"
    )
    assert a == b
    assert "srsltid" not in a


def test_alternative_dedupe_key_collapses_same_model():
    k1 = alternative_dedupe_key(
        "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=aaa",
        "RocwooD 3 Ton Trolley Jack RWTJ3",
        "rocwood.co.uk",
    )
    k2 = alternative_dedupe_key(
        "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=bbb",
        "RocwooD 3 Ton Trolley Jack RWTJ3",
        "rocwood.co.uk",
    )
    assert k1 == k2


def test_clarke_is_not_same_product_as_sgs():
    assert not is_same_product(
        "Clarke CTJ3QLG 3 Tonne Low Profile Trolley Jack",
        "SGS 3 Tonne Low Profile Trolley Jack",
        "3 Tonne Low Profile Trolley Jack (STJ3LP)",
    )
    assert is_same_product(
        "SGS 3 Tonne Low Profile Trolley Jack STJ3LP Amazon",
        "SGS 3 Tonne Low Profile Trolley Jack",
        "3 Tonne Low Profile Trolley Jack (STJ3LP)",
    )


def test_parse_spec_rows_skips_markdown_link_noise():
    md = """
- Brand: RocwooD
- Lift Capacity: 3 Tonnes
- [My Profile](https://example.com/profile): junk
- Capacity: 3 tonne
"""
    rows = parse_spec_rows(md)
    attrs = [r["attribute"].lower() for r in rows]
    assert any("brand" in a for a in attrs)
    assert any("capacity" in a or "lift" in a for a in attrs)
    assert not any("profile" in a for a in attrs)


def test_suitable_alternatives_dedupes_duplicate_urls():
    ledger = FactLedger(
        claims=[
            Claim(
                claim_id="C1",
                statement="3 tonne capacity steel construction with nylon wheels and 2 year warranty",
                claim_type="spec",
                evidence=[Evidence(source_id=1, source_label="s", excerpt="Capacity: 3 tonne")],
                status="VERIFIED",
            )
        ]
    )
    alts = [
        {
            "source_id": 10,
            "url": "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=a",
            "domain": "rocwood.co.uk",
            "title": "RocwooD 3 Ton RWTJ3",
            "spec_texts": ["Lift Capacity: 3 Tonnes", "Material: Steel", "Warranty: 1 year", "Wheels: nylon"],
        },
        {
            "source_id": 11,
            "url": "https://www.rocwood.co.uk/product/rocwood-3ton-trolley-jack/?srsltid=b",
            "domain": "rocwood.co.uk",
            "title": "RocwooD 3 Ton RWTJ3",
            "spec_texts": ["Lift Capacity: 3 Tonnes", "Material: Steel", "Warranty: 1 year", "Wheels: nylon"],
        },
        {
            "source_id": 12,
            "url": "https://www.drapertools.com/product/draper-expert-24271",
            "domain": "drapertools.com",
            "title": "Draper Expert 24271",
            "spec_texts": ["Capacity: 3 tonne", "Material: Steel", "Warranty: 12 months", "Wheels: nylon"],
        },
    ]
    suitable = suitable_alternatives(
        ledger=ledger, alternatives=alts, subject_source_id=1, min_overlap=2
    )
    assert len(suitable) == 2
    domains = {a["domain"] for a in suitable}
    assert domains == {"rocwood.co.uk", "drapertools.com"}



def test_tiktok_is_not_product_pdp():
    assert not looks_like_pdp_url(
        "https://www.tiktok.com/@sgs_engineering/video/7670191220760546582",
        "Trolley Jack STJ3LP — Essential Garage",
    )


def test_alternative_dedupe_key_collapses_cross_domain_model_variants():
    # Same underlying model code should dedupe across retailer domains.
    k1 = alternative_dedupe_key(
        "https://www.primetools.co.uk/product/bahco-bh13000-extra-compact-trolley-jack-3-tonne/",
        "Bahco BH13000 Extra Compact Trolley Jack 3 Tonne",
        "primetools.co.uk",
    )
    k2 = alternative_dedupe_key(
        "https://sbtoolsuk.com/products/bahco-bahbh13000-bh13000-extra-compact-trolley-jack-3t",
        "Bahco BAHBH13000 BH13000 Extra Compact Trolley Jack 3T",
        "sbtoolsuk.com",
    )
    assert k1 == k2
    assert k1.startswith("model|")
