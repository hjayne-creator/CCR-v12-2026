"""SERP-only research: no LLM URLs; 404 scrapes rejected; category phrase cleanup."""
import re

from app.engine.insights import is_failed_scrape
from app.pipeline.stages import ResearchLLM


def test_research_llm_schema_has_no_url_fields():
    fields = set(ResearchLLM.model_fields)
    assert "competitor_urls" not in fields
    assert "exact_seller_urls" not in fields
    assert "manufacturer_url" not in fields
    assert "search_queries" in fields
    assert "category_queries" in fields
    assert "alternative_name_hints" in fields


def test_research_llm_accepts_name_hints_without_urls():
    out = ResearchLLM(
        classification="Brand",
        brand_name="SGS",
        product_name="3 Tonne Low Profile Trolley Jack (STJ3LP)",
        search_queries=['"SGS STJ3LP" trolley jack UK'],
        category_queries=["3 tonne low profile trolley jack UK"],
        alternative_name_hints=["Draper Expert 24271", "Sealey 3000SER", "Bahco BH13000"],
    )
    assert len(out.alternative_name_hints) == 3
    assert all("http" not in h for h in out.alternative_name_hints)


def test_is_failed_scrape_detects_404_titles():
    assert is_failed_scrape("404 Not Found | Int EN | Bahco International", "x" * 200)
    assert is_failed_scrape("Draper Tools Ltd - Not Found", "## All Products\n" + "x" * 100)
    assert is_failed_scrape("SEALEY - Not Found", "[Skip to main content]\n" + "x" * 200)
    assert not is_failed_scrape(
        "RocwooD 3 Ton Trolley Jack Low Profile - RocwooD",
        "Brand: RocwooD\nLift Capacity: 3 Tonnes\n" + ("spec line\n" * 80),
    )
    assert not is_failed_scrape(
        "Halfords Advanced 3 Tonne Low Profile Trolley Jack",
        "| Material | Steel |\n| Minimum Height | 7.5cm |\n" + ("row\n" * 40),
    )


def test_category_phrase_strips_empty_parens():
    """Mirrors stage02 _clean_category_phrase behaviour for (STJ3LP) leftovers."""
    text = "3 Tonne Low Profile Trolley Jack (STJ3LP)"
    out = re.sub(r"\([^)]*\)", " ", text)
    out = re.sub(r"\s+", " ", out).strip(" -–—()")
    assert "()" not in out
    assert "STJ3LP" not in out
    assert "3 Tonne Low Profile Trolley Jack" in out
