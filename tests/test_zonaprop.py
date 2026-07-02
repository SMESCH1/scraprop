"""Tests for the Zonaprop adapter (Task 6)."""
from pathlib import Path

from scraprop.sources.zonaprop import Zonaprop
from scraprop.models import Listing

FIX = Path(__file__).parent / "fixtures"


def test_id_from_url():
    zp = Zonaprop()
    assert zp.id_from_url(
        "https://www.zonaprop.com.ar/propiedades/clasificado/veclapin-venta-departamento-4-ambientes-belgrano-apto-credi-59430039.html"
    ) == "ZP-59430039"
    assert zp.id_from_url(
        "https://www.zonaprop.com.ar/propiedades/clasificado/some-prop-59430039.html?n_src=Listado"
    ) == "ZP-59430039"
    assert zp.id_from_url("https://www.zonaprop.com.ar/departamentos-venta-belgrano.html") is None


def test_parse_search_extracts_cards():
    zp = Zonaprop()
    html = (FIX / "zonaprop_search.html").read_text(encoding="utf-8")
    listings = zp.parse_search(html, "https://www.zonaprop.com.ar/departamentos-venta-belgrano.html")
    assert len(listings) >= 1
    assert all(l.listing_id.startswith("ZP-") for l in listings)
    assert any(l.price for l in listings)
    assert any(l.surface_m2 == 86 for l in listings)
    assert any(l.rooms == 4 for l in listings)  # ambientes, not dormitorios


def test_parse_detail_enriches():
    zp = Zonaprop()
    html = (FIX / "zonaprop_detail.html").read_text(encoding="utf-8")
    listing = Listing(source="zonaprop", listing_id="ZP-59430039", url="https://www.zonaprop.com.ar/propiedades/clasificado/veclapin-venta-departamento-4-ambientes-belgrano-apto-credi-59430039.html")
    listing = zp.parse_detail(html, listing)
    assert listing.description
    assert listing.rooms == 4
    assert listing.price == 215000.0
    assert listing.currency == "USD"
    assert listing.surface_m2 == 86
    assert listing.title
