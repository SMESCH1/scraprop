"""Tests for the Argenprop source adapter (TDD — fixtures already in tests/fixtures/)."""
from pathlib import Path

from scraprop.sources.argenprop import Argenprop
from scraprop.models import Listing

FIX = Path(__file__).parent / "fixtures"


def test_id_from_url():
    ap = Argenprop()
    assert ap.id_from_url(
        "https://www.argenprop.com/departamento-en-venta-en-belgrano--12345678"
    ) == "AP-12345678"
    assert ap.id_from_url("https://www.argenprop.com/inmobiliarias") is None


def test_parse_search_extracts_cards():
    ap = Argenprop()
    html = (FIX / "argenprop_search.html").read_text(encoding="utf-8")
    listings = ap.parse_search(
        html, "https://www.argenprop.com/departamento-venta-barrio-belgrano"
    )
    assert len(listings) >= 1
    # all ids must follow AP- pattern
    assert all(l.listing_id.startswith("AP-") for l in listings)
    # at least one card has a price
    assert any(l.price is not None for l in listings)
    # at least one card has a surface_m2 parsed (m² regex correctly captures digits before m²)
    assert any(l.surface_m2 is not None for l in listings)
    # first card (AP-19858716) has surface 142 m²
    assert any(l.surface_m2 == 142 for l in listings)


def test_parse_detail_enriches():
    ap = Argenprop()
    html = (FIX / "argenprop_detail.html").read_text(encoding="utf-8")
    listing = Listing(
        source="argenprop",
        listing_id="AP-1",
        url="https://www.argenprop.com/x--1",
    )
    listing = ap.parse_detail(html, listing)
    assert listing.description  # assembled text blob for the LLM


def test_parse_detail_overrides_rooms_with_ambientes():
    """parse_detail must set rooms=ambientes (4) even when card already set rooms=3 (dorm)."""
    ap = Argenprop()
    html = (FIX / "argenprop_detail.html").read_text(encoding="utf-8")
    listing = Listing(
        source="argenprop",
        listing_id="AP-1",
        url="https://www.argenprop.com/x--1",
    )
    listing.rooms = 3  # simulate search-card value (dormitorios)
    ap.parse_detail(html, listing)
    assert listing.rooms == 4  # detail's ambientes must override card's dormitorios
