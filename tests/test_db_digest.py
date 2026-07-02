from tests.conftest import make_record


def test_top_undigested_returns_only_passed_and_undigested(db):
    db.upsert(make_record("MLA-1", score=8, passed=1, digested_at=None))
    db.upsert(make_record("MLA-2", score=9, passed=0, digested_at=None))  # no pasa
    db.upsert(make_record("MLA-3", score=7, passed=1, digested_at="2020-01-01"))  # ya digerida
    rows = db.top_undigested(5)
    ids = [r["listing_id"] for r in rows]
    assert ids == ["MLA-1"]


def test_top_undigested_orders_by_score_then_price(db):
    db.upsert(make_record("MLA-1", score=8, price_usd=120000))
    db.upsert(make_record("MLA-2", score=9, price_usd=150000))
    db.upsert(make_record("MLA-3", score=9, price_usd=110000))
    rows = db.top_undigested(5)
    assert [r["listing_id"] for r in rows] == ["MLA-3", "MLA-2", "MLA-1"]


def test_top_undigested_excludes_unavailable(db):
    db.upsert(make_record("MLA-1", score=8, status="finalizada"))
    db.upsert(make_record("MLA-2", score=7, status="activa"))
    assert [r["listing_id"] for r in db.top_undigested(5)] == ["MLA-2"]


def test_mark_digested_sets_timestamp(db):
    db.upsert(make_record("MLA-1", score=8))
    db.mark_digested(["MLA-1"])
    assert db.top_undigested(5) == []  # ya no aparece como no-digerida


def test_top_digested_fill_excludes_given_ids(db):
    db.upsert(make_record("MLA-1", score=8, digested_at="2020-01-01"))
    db.upsert(make_record("MLA-2", score=7, digested_at="2020-01-01"))
    rows = db.top_digested_fill(5, exclude_ids={"MLA-1"})
    assert [r["listing_id"] for r in rows] == ["MLA-2"]
