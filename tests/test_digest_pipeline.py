import sys
import types

# Stub playwright/patchright so importing pipeline doesn't fail in test env
for _mod in ("patchright", "patchright.sync_api",
             "playwright", "playwright.sync_api"):
    if _mod not in sys.modules:
        sys.modules[_mod] = types.ModuleType(_mod)
# Provide sync_playwright symbol that fetch.py imports
_pw_stub = sys.modules["playwright.sync_api"]
if not hasattr(_pw_stub, "sync_playwright"):
    _pw_stub.sync_playwright = None  # type: ignore[attr-defined]

import scraprop.pipeline as pipeline
from scraprop import config
from scraprop.db import DB
from tests.conftest import make_record


def test_digest_picks_new_then_fill_and_marks_only_new(tmp_path, monkeypatch):
    # DB temporal apuntada por el pipeline
    db_path = tmp_path / "d.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    d = DB(db_path)
    d.upsert(make_record("MLA-NEW1", score=9, digested_at=None))
    d.upsert(make_record("MLA-NEW2", score=8, digested_at=None))
    d.upsert(make_record("MLA-OLD1", score=7, digested_at="2020-01-01"))
    d.close()

    sent = {}
    monkeypatch.setattr(config.Settings, "load",
                        classmethod(lambda cls: config.Settings(None, None, None, "m", None)))
    def fake_send(settings, msg, **kw):
        sent["msg"] = msg
        sent["kw"] = kw
        return True
    monkeypatch.setattr(pipeline.notify, "send", fake_send)

    pipeline.digest(n=3)

    # se envió con las 2 nuevas primero + 1 de relleno
    assert "MLA" not in sent["msg"]  # el id no va en el texto, pero sí las 3 filas
    assert sent["msg"].count("🆕") == 2

    # las nuevas quedaron marcadas; el relleno no se re-marca (sigue disponible como relleno)
    d2 = DB(db_path)
    assert d2.top_undigested(5) == []            # NEW1/NEW2 ya digeridas
    assert len(d2.top_digested_fill(5, set())) == 3  # las 3 ahora digeridas
    d2.close()


def test_digest_no_marca_digested_si_send_falla(tmp_path, monkeypatch):
    """Si notify.send devuelve False, las nuevas NO deben quedar marcadas como digeridas."""
    db_path = tmp_path / "f.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    d = DB(db_path)
    d.upsert(make_record("MLA-FAIL1", score=9, digested_at=None))
    d.upsert(make_record("MLA-FAIL2", score=8, digested_at=None))
    d.close()

    monkeypatch.setattr(config.Settings, "load",
                        classmethod(lambda cls: config.Settings(None, None, None, "m", None)))
    monkeypatch.setattr(pipeline.notify, "send", lambda settings, msg, **kw: False)

    pipeline.digest(n=3)

    # Las nuevas NO deben haberse marcado: deben seguir apareciendo en top_undigested
    d2 = DB(db_path)
    undigested = d2.top_undigested(5)
    d2.close()
    assert len(undigested) == 2, f"esperaba 2 sin digerir, got {len(undigested)}"
    ids = {r["listing_id"] for r in undigested}
    assert "MLA-FAIL1" in ids
    assert "MLA-FAIL2" in ids


def test_digest_sin_novedades_cuando_no_hay_nada(tmp_path, monkeypatch):
    db_path = tmp_path / "e.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    DB(db_path).close()
    monkeypatch.setattr(config.Settings, "load",
                        classmethod(lambda cls: config.Settings(None, None, None, "m", None)))
    sent = {}
    monkeypatch.setattr(pipeline.notify, "send",
                        lambda settings, msg, **kw: sent.setdefault("msg", msg) or True)
    pipeline.digest(n=5)
    assert "sin novedades" in sent["msg"].lower()
