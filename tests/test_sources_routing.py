from scraprop.sources import adapter_for_url
from scraprop.sources.mercadolibre import MercadoLibre


def test_routes_ml_url():
    a = adapter_for_url("https://listado.mercadolibre.com.ar/inmuebles/ph/venta/x/")
    assert isinstance(a, MercadoLibre)


def test_ml_id_from_url():
    a = adapter_for_url("https://articulo.mercadolibre.com.ar/MLA-123-depto")
    assert a.id_from_url("https://articulo.mercadolibre.com.ar/MLA-123-depto") == "MLA-123"


def test_unknown_domain_returns_none():
    assert adapter_for_url("https://example.com/foo") is None
