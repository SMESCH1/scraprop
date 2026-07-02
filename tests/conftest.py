"""Fixtures compartidos de tests."""
import pytest

from scraprop.db import DB


@pytest.fixture
def db(tmp_path):
    """DB SQLite en un archivo temporal, aislada por test."""
    d = DB(tmp_path / "test.db")
    yield d
    d.close()


def make_record(listing_id, *, score=5.0, passed=1, price_usd=100000,
                neighbourhood="Belgrano", surface_m2=95, status="activa",
                summary="+jardin", digested_at=None):
    """Arma un record mínimo para upsert() en tests."""
    return {
        "listing_id": listing_id, "source": "mercadolibre",
        "url": f"https://x/{listing_id}", "signature": listing_id,
        "title": "t", "neighbourhood": neighbourhood, "property_type": "departamento",
        "price_usd": price_usd, "surface_m2": surface_m2, "rooms": 3,
        "outdoor": "jardin", "score": score, "passed": passed, "breakdown": {},
        "summary": summary, "status": status, "tracked": 0, "notified": 0,
        "raw": {}, "digested_at": digested_at,
    }
