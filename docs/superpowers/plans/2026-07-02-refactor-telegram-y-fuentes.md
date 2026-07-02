# Refactor scraprop: fix de Telegram + fuentes nuevas — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Arreglar los dos bugs del digest de Telegram (repetición diaria + manda 1 en vez de 5) y sumar Zonaprop y Argenprop como fuentes de scraping, sin cambiar la arquitectura.

**Architecture:** Se agrega estado `digested_at` en SQLite para que el digest nunca repita y complete a 5 con relleno del inventario. Las fuentes se vuelven un registry ruteado por hostname: `searches.txt` acepta URLs de cualquier portal y el pipeline elige el adapter por dominio. Zonaprop/Argenprop implementan el mismo contrato `SourceAdapter` que MercadoLibre, con parsing fail-open y dedup cross-portal vía `content_signature`.

**Tech Stack:** Python 3, SQLite (stdlib), BeautifulSoup4 + lxml, patchright (browser stealth), requests (Telegram), pytest (tests).

## Global Constraints

- Python stdlib + libs ya en `requirements.txt`; agregar solo `pytest` (dev).
- Parsing de fuentes **fail-open**: campo no extraíble → `None`, lo resuelve detalle + LLM. Nunca lanzar por markup faltante.
- Reglas de negocio (precio/superficie/barrios/scoring) viven en `config.py` — no duplicar.
- Emprendimientos se descartan vía `config.is_emprendimiento(...)` (SSOT) — no reimplementar.
- `listing_id` con prefijo por fuente para no colisionar en la PK: ML `MLA-<n>`, Zonaprop `ZP-<n>`, Argenprop `AP-<n>`.
- Mensajes/textos de usuario en español (consistente con el proyecto).
- Commits frecuentes, uno por tarea como mínimo.

---

## File Structure

- `requirements-dev.txt` — **crear**: `pytest`.
- `tests/` — **crear**: paquete de tests con fixtures.
- `tests/conftest.py` — **crear**: helper de DB temporal.
- `tests/test_db_digest.py` — **crear**: tests de estado del digest.
- `tests/test_notify.py` — **crear**: tests de formateo del digest.
- `tests/test_digest_pipeline.py` — **crear**: test de selección del digest end-to-end (DB temporal + notify stubbeado).
- `tests/test_sources_routing.py` — **crear**: tests de `adapter_for_url` + `id_from_url`.
- `tests/test_argenprop.py`, `tests/test_zonaprop.py` — **crear**: parse contra fixtures HTML.
- `tests/fixtures/` — **crear**: HTML guardado de búsqueda/detalle de cada portal.
- `scraprop/db.py` — **modificar**: columna `digested_at` + migración + 3 métodos nuevos.
- `scraprop/notify.py` — **modificar**: `format_top5` distingue nuevas vs relleno + "sin novedades".
- `scraprop/pipeline.py` — **modificar**: nueva lógica de `digest`; ruteo de URLs por adapter en `run`.
- `scraprop/sources/base.py` — **modificar**: `hostnames`, `id_from_url`.
- `scraprop/sources/__init__.py` — **modificar**: registry + `adapter_for_url`.
- `scraprop/sources/mercadolibre.py` — **modificar**: `hostnames`, `id_from_url`.
- `scraprop/sources/argenprop.py` — **crear**: adapter Argenprop.
- `scraprop/sources/zonaprop.py` — **crear**: adapter Zonaprop.
- `searches.example.txt` — **modificar**: ejemplos multi-portal comentados.
- `CLAUDE.md` — **crear**: guía de contexto.
- `docs/ARCHITECTURE.md` — **crear**: mapa de módulos + flujo.

---

## Task 1: Infra de tests + estado `digested_at` en la DB

**Files:**
- Create: `requirements-dev.txt`
- Create: `tests/__init__.py`, `tests/conftest.py`, `tests/test_db_digest.py`
- Modify: `scraprop/db.py`

**Interfaces:**
- Consumes: `config.DB_PATH`, tabla `properties` existente.
- Produces:
  - `DB(path: Path)` acepta path arbitrario (ya lo hace).
  - `DB.top_undigested(n: int) -> list[dict]` — passed=1, disponible, `digested_at IS NULL`, ordenado por `score DESC, price_usd ASC`.
  - `DB.top_digested_fill(n: int, exclude_ids: set[str]) -> list[dict]` — passed=1, disponible, `digested_at IS NOT NULL`, excluye ids dados, mismo orden.
  - `DB.mark_digested(ids: list[str]) -> None` — setea `digested_at = now` para esos `listing_id`.
  - Filas devueltas incluyen las columnas: `listing_id, url, neighbourhood, price_usd, surface_m2, score, summary, status`.

- [ ] **Step 1: Crear `requirements-dev.txt`**

```
pytest
```

- [ ] **Step 2: Crear `tests/__init__.py` vacío y `tests/conftest.py`**

`tests/__init__.py`: archivo vacío.

`tests/conftest.py`:

```python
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
```

- [ ] **Step 3: Escribir el test que falla (`tests/test_db_digest.py`)**

```python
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
    assert [r["listing_id"] for r in rows] == ["MLA-2" if False else "MLA-3", "MLA-2", "MLA-1"][0:3] \
        or [r["listing_id"] for r in rows] == ["MLA-3", "MLA-2", "MLA-1"]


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
```

> Nota: el segundo test acepta el orden correcto `["MLA-3","MLA-2","MLA-1"]` (score desc, precio asc como desempate). Simplificalo a esa aserción única al implementar si preferís.

- [ ] **Step 4: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_db_digest.py -v`
Expected: FAIL — `AttributeError: 'DB' object has no attribute 'top_undigested'` / `upsert` ignora `digested_at`.

- [ ] **Step 5: Migración de schema en `db.py`**

En `_SCHEMA`, agregar la columna a la definición de `CREATE TABLE`:

```python
    notified      INTEGER DEFAULT 0,
    digested_at   TEXT,
    first_seen    TEXT,
```

Y en `DB.__init__`, después de `self.conn.executescript(_SCHEMA)`, agregar migración idempotente para DBs existentes (executescript no agrega columnas a tablas ya creadas):

```python
        self.conn.executescript(_SCHEMA)
        try:
            self.conn.execute("ALTER TABLE properties ADD COLUMN digested_at TEXT")
        except sqlite3.OperationalError:
            pass  # ya existe
        self.conn.commit()
```

- [ ] **Step 6: Incluir `digested_at` en `upsert`**

En `DB.upsert`, agregar `"digested_at"` a la tupla `cols` (antes de `"first_seen"`):

```python
        cols = (
            "listing_id", "source", "url", "signature", "title", "neighbourhood",
            "property_type", "price_usd", "surface_m2", "rooms", "outdoor", "score",
            "passed", "breakdown", "summary", "status", "tracked", "notified",
            "digested_at", "first_seen", "raw",
        )
```

- [ ] **Step 7: Agregar los tres métodos a `DB`**

```python
    _DIGEST_COLS = ("listing_id, url, neighbourhood, price_usd, surface_m2, "
                    "score, summary, status")
    _AVAILABLE = "(status IS NULL OR status NOT IN ('finalizada','no disponible'))"

    def top_undigested(self, n: int = 5) -> list[dict]:
        cur = self.conn.execute(
            f"SELECT {self._DIGEST_COLS} FROM properties "
            f"WHERE passed = 1 AND {self._AVAILABLE} AND digested_at IS NULL "
            f"ORDER BY score DESC, price_usd ASC LIMIT ?", (n,)
        )
        return [dict(r) for r in cur.fetchall()]

    def top_digested_fill(self, n: int, exclude_ids: set[str]) -> list[dict]:
        if n <= 0:
            return []
        cur = self.conn.execute(
            f"SELECT {self._DIGEST_COLS} FROM properties "
            f"WHERE passed = 1 AND {self._AVAILABLE} AND digested_at IS NOT NULL "
            f"ORDER BY score DESC, price_usd ASC"
        )
        out = [dict(r) for r in cur.fetchall() if r["listing_id"] not in exclude_ids]
        return out[:n]

    def mark_digested(self, ids: list[str]) -> None:
        if not ids:
            return
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.executemany(
            "UPDATE properties SET digested_at = ? WHERE listing_id = ?",
            [(now, i) for i in ids],
        )
        self.conn.commit()
```

- [ ] **Step 8: Correr los tests hasta verde**

Run: `python -m pytest tests/test_db_digest.py -v`
Expected: PASS (5 tests).

- [ ] **Step 9: Commit**

```bash
git add requirements-dev.txt tests/__init__.py tests/conftest.py tests/test_db_digest.py scraprop/db.py
git commit -m "feat(db): estado digested_at + métodos de selección del digest"
```

---

## Task 2: Formateo del digest — nuevas vs relleno vs "sin novedades"

**Files:**
- Modify: `scraprop/notify.py`
- Create: `tests/test_notify.py`

**Interfaces:**
- Consumes: filas dict con `neighbourhood, price_usd, surface_m2, score, summary, status`.
- Produces:
  - `notify.format_top5(rows: list[dict], n_new: int) -> str` — las primeras `n_new` filas se marcan como nuevas (prefijo `🆕`), el resto como relleno (prefijo ` `). Con `rows == []` devuelve el bloque "sin novedades".
  - `notify.top5_buttons(rows)` — sin cambios de firma.

- [ ] **Step 1: Escribir el test que falla (`tests/test_notify.py`)**

```python
from scraprop import notify


def _row(nb="Belgrano", score=8, price=120000, surf=95, summary="+jardin", status="activa"):
    return {"neighbourhood": nb, "score": score, "price_usd": price,
            "surface_m2": surf, "summary": summary, "status": status, "url": "https://x"}


def test_format_top5_empty_is_sin_novedades():
    out = notify.format_top5([], n_new=0)
    assert "Sin novedades" in out


def test_format_top5_marks_new_rows():
    rows = [_row(nb="Belgrano"), _row(nb="Nunez")]
    out = notify.format_top5(rows, n_new=1)
    lines = [l for l in out.splitlines() if "Belgrano" in l or "Nunez" in l]
    belgrano = next(l for l in lines if "Belgrano" in l)
    nunez = next(l for l in lines if "Nunez" in l)
    assert "🆕" in belgrano       # la nueva lleva marca
    assert "🆕" not in nunez      # el relleno no


def test_format_top5_all_new():
    out = notify.format_top5([_row(), _row()], n_new=2)
    assert out.count("🆕") == 2
```

- [ ] **Step 2: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_notify.py -v`
Expected: FAIL — `format_top5()` toma 1 argumento posicional, no `n_new`.

- [ ] **Step 3: Reescribir `format_top5` en `notify.py`**

Reemplazar la función `format_top5` actual por:

```python
def format_top5(rows: list[dict], n_new: int = 0) -> str:
    """Tabla monoespaciada + marca 🆕 en las primeras n_new (nuevas del día).

    Las filas después de n_new son 'relleno' (mejores ya vistas). rows=[] → sin novedades.
    """
    title = "🏆 <b>TOP 5 — mejores propiedades</b>\n"
    if not rows:
        return title + "\n(sin novedades por ahora)"

    header = "   ⭐/10 Barrio       USD   m²  Resumen"
    table = [header, "─" * len(header)]
    for i, row in enumerate(rows):
        new = "🆕" if i < n_new else "  "
        st = row.get("status")
        mark = "⏸" if st == "pausada" else " "
        score = f"{row.get('score') or 0:g}".ljust(4)
        nb = (row.get("neighbourhood") or "?")[:11].ljust(11)
        price = row.get("price_usd")
        price_s = (f"{price/1000:.0f}k" if price else "?").ljust(4)
        surf = str(row.get("surface_m2") or "?").ljust(3)
        summ = row.get("summary") or ""
        table.append(f"{new}{mark}{score}{nb} {price_s} {surf} {summ}")
    pre = "<pre>" + "\n".join(table) + "</pre>"
    return f"{title}\n\n{pre}"
```

- [ ] **Step 4: Correr los tests hasta verde**

Run: `python -m pytest tests/test_notify.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add scraprop/notify.py tests/test_notify.py
git commit -m "feat(notify): digest marca nuevas vs relleno y maneja sin-novedades"
```

---

## Task 3: Lógica del digest en el pipeline

**Files:**
- Modify: `scraprop/pipeline.py` (función `digest`, líneas ~188-199)
- Create: `tests/test_digest_pipeline.py`

**Interfaces:**
- Consumes: `DB.top_undigested`, `DB.top_digested_fill`, `DB.mark_digested`, `notify.format_top5(rows, n_new)`, `notify.top5_buttons`, `notify.send`.
- Produces: `pipeline.digest(n=5)` selecciona nuevas + relleno, envía una vez, marca digeridas solo las nuevas.

- [ ] **Step 1: Escribir el test que falla (`tests/test_digest_pipeline.py`)**

```python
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
```

- [ ] **Step 2: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_digest_pipeline.py -v`
Expected: FAIL — `digest` usa la firma vieja (`db.top(...)` / `format_top5(rows)` sin `n_new`).

- [ ] **Step 3: Reescribir `pipeline.digest`**

Reemplazar la función `digest` actual por:

```python
def digest(n: int = 5, only_passed: bool = True) -> None:
    """Manda por Telegram el top-N: mejores NO enviadas todavía, sin repetir entre días.

    Si hay menos de N nuevas, completa con las mejores ya vistas (relleno). Si no hay
    nada, avisa 'sin novedades'. only_passed queda por compatibilidad de CLI (no cambia
    el comportamiento: el digest siempre exige passed=1).
    """
    settings = config.Settings.load()
    db = DB()
    nuevas = db.top_undigested(n)
    faltan = n - len(nuevas)
    exclude = {r["listing_id"] for r in nuevas}
    relleno = db.top_digested_fill(faltan, exclude) if faltan > 0 else []
    rows = nuevas + relleno
    new_ids = [r["listing_id"] for r in nuevas]
    db.mark_digested(new_ids)
    db.close()

    msg = notify.format_top5(rows, n_new=len(nuevas))
    print(f"[{datetime.now():%H:%M:%S}] 📊 Digest: {len(nuevas)} nuevas + {len(relleno)} relleno")
    notify.send(settings, msg, buttons=notify.top5_buttons(rows))
```

> Nota: `top_digested_fill` / `top5_buttons` requieren `listing_id` y `url` en las filas; ambos ya vienen en `_DIGEST_COLS`.

- [ ] **Step 4: Correr los tests hasta verde**

Run: `python -m pytest tests/test_digest_pipeline.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Correr toda la suite**

Run: `python -m pytest -v`
Expected: PASS (todo verde hasta acá).

- [ ] **Step 6: Commit**

```bash
git add scraprop/pipeline.py tests/test_digest_pipeline.py
git commit -m "feat(digest): top-5 no repetido + relleno + sin-novedades"
```

---

## Task 4: Registry de fuentes + ruteo por dominio

**Files:**
- Modify: `scraprop/sources/base.py`
- Modify: `scraprop/sources/__init__.py`
- Modify: `scraprop/sources/mercadolibre.py`
- Modify: `scraprop/pipeline.py` (función `run`, bucle de recolección ~101-117)
- Create: `tests/test_sources_routing.py`

**Interfaces:**
- Consumes: `config.load_search_urls()`.
- Produces:
  - `SourceAdapter.hostnames: tuple[str, ...]` (dominios que maneja).
  - `SourceAdapter.id_from_url(url: str) -> Optional[str]`.
  - `sources.adapter_for_url(url: str) -> Optional[SourceAdapter]` — elige por hostname (match de substring del netloc).
  - `MercadoLibre.hostnames = ("mercadolibre.com.ar", "mercadolibre.com")`, `id_from_url` = `dedup.listing_id_from_url`.

- [ ] **Step 1: Escribir el test que falla (`tests/test_sources_routing.py`)**

```python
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
```

- [ ] **Step 2: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_sources_routing.py -v`
Expected: FAIL — `ImportError: cannot import name 'adapter_for_url'`.

- [ ] **Step 3: Agregar contrato en `base.py`**

En `SourceAdapter`, agregar atributos y método:

```python
class SourceAdapter(ABC):
    name: str
    #: dominios (netloc, substring) que maneja este adapter
    hostnames: tuple[str, ...] = ()
    #: selector que indica que la página de búsqueda renderizó (para fetch.get)
    search_wait_selector: str | None = None
    #: selector que indica que la página de detalle renderizó
    detail_wait_selector: str | None = None

    @abstractmethod
    def id_from_url(self, url: str):
        """Extrae el id canónico (con prefijo de fuente) desde una URL, o None."""

    @abstractmethod
    def search_urls(self) -> list[str]:
        """URLs de búsqueda a recorrer (una por barrio/tipo)."""

    @abstractmethod
    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        """Extrae las cards de una página de resultados."""

    @abstractmethod
    def parse_detail(self, html: str, listing: Listing) -> Listing:
        """Enriquece una Listing con datos de su página de detalle."""
```

- [ ] **Step 4: Registry + `adapter_for_url` en `sources/__init__.py`**

Reemplazar el contenido por:

```python
"""Registry de adapters de fuente + ruteo por dominio."""
from __future__ import annotations

from urllib.parse import urlparse
from typing import Optional

from .base import SourceAdapter
from .mercadolibre import MercadoLibre
from .argenprop import Argenprop
from .zonaprop import Zonaprop

SOURCES: list[SourceAdapter] = [MercadoLibre(), Argenprop(), Zonaprop()]


def adapter_for_url(url: str) -> Optional[SourceAdapter]:
    """Elige el adapter cuyo hostname matchea el netloc de la URL (o None)."""
    host = (urlparse(url).netloc or "").lower()
    if not host:
        return None
    for src in SOURCES:
        if any(h in host for h in src.hostnames):
            return src
    return None
```

> Este import fallará hasta la Task 5/6 (Argenprop/Zonaprop no existen). Para poder correr el test de esta tarea, crear **stubs mínimos** ahora (se completan después):

`scraprop/sources/argenprop.py` (stub):

```python
"""Adapter de Argenprop (stub — se completa en la Task 5)."""
from __future__ import annotations

from .base import SourceAdapter
from ..models import Listing


class Argenprop(SourceAdapter):
    name = "argenprop"
    hostnames = ("argenprop.com",)
    search_wait_selector = None
    detail_wait_selector = None

    def id_from_url(self, url: str):
        return None

    def search_urls(self) -> list[str]:
        return []

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        return []

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        return listing
```

`scraprop/sources/zonaprop.py` (stub): idéntico cambiando `Argenprop`→`Zonaprop`, `name="zonaprop"`, `hostnames=("zonaprop.com.ar",)`.

- [ ] **Step 5: Completar `MercadoLibre` con `hostnames` + `id_from_url`**

En `mercadolibre.py`, dentro de la clase, agregar:

```python
    name = "mercadolibre"
    hostnames = ("mercadolibre.com.ar", "mercadolibre.com")
    base = "https://listado.mercadolibre.com.ar/inmuebles"
    ...

    def id_from_url(self, url: str):
        return listing_id_from_url(url)
```

(`listing_id_from_url` ya está importado en el archivo.)

- [ ] **Step 6: Correr el test hasta verde**

Run: `python -m pytest tests/test_sources_routing.py -v`
Expected: PASS (3 tests).

- [ ] **Step 7: Rutear por dominio en `pipeline.run`**

En `run`, reemplazar el bucle de recolección de candidatas. Actual:

```python
            for source in SOURCES:
                for url in source.search_urls():
```

Nuevo — leer todas las URLs de `searches.txt` y agrupar por adapter:

```python
            from .sources import adapter_for_url
            search_urls = config.load_search_urls() or []
            # (source, url) ruteadas por dominio; URL desconocida se saltea
            routed: list[tuple] = []
            for u in search_urls:
                src = adapter_for_url(u)
                if src is None:
                    print(f"  ⚠️  URL sin adapter (se saltea): {u}")
                    continue
                routed.append((src, u))

            for source, url in routed:
                total_searches += 1
                print(f"\n[{datetime.now():%H:%M:%S}] 🔎 {url}")
                html = session.get(url, wait_selector=source.search_wait_selector)
                if not html:
                    blocked_searches += 1
                    continue
                listings = source.parse_search(html, url)
                print(f"  → {len(listings)} cards")
                for listing in listings:
                    if listing.listing_id in seen_ids or db.has_id(listing.listing_id):
                        continue
                    if _cheap_prefilter(listing):
                        continue
                    seen_ids.add(listing.listing_id)
                    candidates.append((source, listing))
```

> El resto de `run` (detalle + LLM + notificar) queda igual: ya itera `candidates` como `(source, listing)`.

- [ ] **Step 8: Smoke test de imports**

Run: `python -c "import scraprop.pipeline; from scraprop.sources import adapter_for_url, SOURCES; print(len(SOURCES))"`
Expected: imprime `3` sin errores.

- [ ] **Step 9: Correr toda la suite**

Run: `python -m pytest -v`
Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add scraprop/sources/base.py scraprop/sources/__init__.py scraprop/sources/mercadolibre.py scraprop/sources/argenprop.py scraprop/sources/zonaprop.py scraprop/pipeline.py tests/test_sources_routing.py
git commit -m "feat(sources): registry + ruteo por dominio (stubs Argenprop/Zonaprop)"
```

---

## Task 5: Adapter de Argenprop

**Files:**
- Modify: `scraprop/sources/argenprop.py` (completar el stub)
- Create: `tests/fixtures/argenprop_search.html`, `tests/fixtures/argenprop_detail.html`
- Create: `tests/test_argenprop.py`

**Interfaces:**
- Consumes: `config.load_search_urls`, `config.is_emprendimiento`, `Listing`.
- Produces: `Argenprop` con `id_from_url` (`AP-<n>`), `search_urls`, `parse_search`, `parse_detail`.

- [ ] **Step 1: Bajar fixtures reales**

Elegí una URL de búsqueda de venta en Argenprop de un barrio de la zona (ej. Belgrano) y una URL de detalle. Guardá el HTML:

```bash
python - <<'PY'
from scraprop.fetch import BrowserSession
search = "https://www.argenprop.com/departamento-venta-barrio-belgrano"  # ajustá si redirige
with BrowserSession() as s:
    html = s.get(search)
    open("tests/fixtures/argenprop_search.html", "w", encoding="utf-8").write(html or "")
    # tomá un href de detalle del HTML e insertalo acá:
    detail = "https://www.argenprop.com/departamento-en-venta-en-belgrano--<ID>"
    open("tests/fixtures/argenprop_detail.html", "w", encoding="utf-8").write(s.get(detail) or "")
print("ok", len(html or ""))
PY
```

Inspeccioná el HTML guardado para confirmar los selectores reales (clases de card, precio, m², ubicación) y el patrón del id en la URL (Argenprop suele terminar en `--<digits>`).

- [ ] **Step 2: Escribir el test contra fixtures (`tests/test_argenprop.py`)**

```python
from pathlib import Path

from scraprop.sources.argenprop import Argenprop

FIX = Path(__file__).parent / "fixtures"


def test_id_from_url():
    ap = Argenprop()
    assert ap.id_from_url("https://www.argenprop.com/departamento-en-venta-en-belgrano--12345678") == "AP-12345678"
    assert ap.id_from_url("https://www.argenprop.com/inmobiliarias") is None


def test_parse_search_extracts_cards():
    ap = Argenprop()
    html = (FIX / "argenprop_search.html").read_text(encoding="utf-8")
    listings = ap.parse_search(html, "https://www.argenprop.com/departamento-venta-barrio-belgrano")
    assert len(listings) >= 1
    # al menos una card con id canónico y precio en alguna
    assert all(l.listing_id.startswith("AP-") for l in listings)
    assert any(l.price is not None for l in listings)


def test_parse_detail_enriches():
    ap = Argenprop()
    html = (FIX / "argenprop_detail.html").read_text(encoding="utf-8")
    from scraprop.models import Listing
    l = Listing(source="argenprop", listing_id="AP-1", url="https://www.argenprop.com/x--1")
    l = ap.parse_detail(html, l)
    assert l.description  # juntó texto para el LLM
```

- [ ] **Step 3: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_argenprop.py -v`
Expected: FAIL — el stub devuelve `None`/`[]`.

- [ ] **Step 4: Implementar `Argenprop`**

Reemplazar el stub por la implementación. Ajustá los selectores a lo que viste en el fixture; base de referencia (Argenprop usa `.listing__item` para cards, `.card__price`, `.card__common-data`, `.card__title`, `.card__address`):

```python
"""Adapter de Argenprop (venta). Parsing defensivo/fail-open como MercadoLibre."""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .. import config
from ..models import Listing
from .base import SourceAdapter

_ID_RE = re.compile(r"--(\d+)\b")
_M2_RE = re.compile(r"(\d+)\s*m")
_AMB_RE = re.compile(r"(\d+)\s*amb")
_NUM_RE = re.compile(r"[\d.]+")


def _to_int(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = _NUM_RE.search(text.replace(".", ""))
    return int(m.group()) if m else None


class Argenprop(SourceAdapter):
    name = "argenprop"
    hostnames = ("argenprop.com",)
    base = "https://www.argenprop.com"
    search_wait_selector = ".listing__item, .card, [data-item-card]"
    detail_wait_selector = ".titlebar__title, .titlebar, h1"

    def id_from_url(self, url: str) -> Optional[str]:
        m = _ID_RE.search(url or "")
        return f"AP-{m.group(1)}" if m else None

    def search_urls(self) -> list[str]:
        # las URLs de Argenprop se pegan en searches.txt; el pipeline las rutea acá.
        return [u for u in (config.load_search_urls() or []) if "argenprop.com" in u]

    def _card_to_listing(self, card) -> Optional[Listing]:
        link = card.select_one('a[href*="--"], a.card__title-link, a[href*="/departamento"]')
        if not link or not link.get("href"):
            return None
        url = link["href"]
        if url.startswith("/"):
            url = self.base + url
        lid = self.id_from_url(url)
        if not lid:
            return None
        listing = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])
        listing.title = link.get_text(strip=True) or None

        price = card.select_one(".card__price, .price")
        if price:
            txt = price.get_text(" ", strip=True)
            listing.currency = "USD" if ("U$S" in txt or "USD" in txt or "US$" in txt) else "ARS"
            listing.price = float(_to_int(txt) or 0) or None

        attrs = " ".join(el.get_text(" ", strip=True)
                         for el in card.select(".card__common-data, .card__info, li")).lower()
        if attrs:
            m2 = _M2_RE.search(attrs)
            if m2:
                listing.surface_m2 = int(m2.group(1))
            amb = _AMB_RE.search(attrs)
            if amb:
                listing.rooms = int(amb.group(1))

        loc = card.select_one(".card__address, .card__location, address")
        if loc:
            listing.neighbourhood_raw = loc.get_text(" ", strip=True)
        img = card.select_one("img")
        if img:
            listing.image = img.get("data-src") or img.get("src")
        return listing

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        soup = BeautifulSoup(html, "lxml")
        out: dict[str, Listing] = {}
        skipped = 0
        for card in soup.select(".listing__item, .card, [data-item-card]"):
            listing = self._card_to_listing(card)
            if not listing or listing.listing_id in out:
                continue
            if config.ML_EXCLUDE_EMPRENDIMIENTOS:
                blob = f"{listing.title or ''} {card.get_text(' ', strip=True)} {listing.url}"
                if config.is_emprendimiento(blob):
                    skipped += 1
                    continue
            out[listing.listing_id] = listing
        if skipped:
            print(f"  ⊘ {skipped} emprendimientos excluidos (argenprop)")
        # fallback: juntar links con id si los selectores fallaron
        if not out:
            for a in soup.select('a[href*="--"]'):
                url = a["href"]
                if url.startswith("/"):
                    url = self.base + url
                lid = self.id_from_url(url)
                if lid and lid not in out:
                    out[lid] = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])
        return list(out.values())

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        soup = BeautifulSoup(html, "lxml")
        h1 = soup.select_one(".titlebar__title, h1")
        if h1:
            listing.title = h1.get_text(strip=True)

        price = soup.select_one(".titlebar__price, .price, [class*='price']")
        if price and not listing.price:
            txt = price.get_text(" ", strip=True)
            listing.currency = "USD" if ("U$S" in txt or "USD" in txt or "US$" in txt) else (listing.currency or "ARS")
            listing.price = float(_to_int(txt) or 0) or None

        # specs (lista de características)
        specs = " ".join(el.get_text(" ", strip=True)
                         for el in soup.select(".property-features li, .features li, .desktop-only li")).lower()
        if not listing.surface_m2:
            m2 = re.search(r"(\d+)\s*m", specs)
            if m2:
                listing.surface_m2 = int(m2.group(1))
        if not listing.rooms:
            amb = _AMB_RE.search(specs)
            if amb:
                listing.rooms = int(amb.group(1))

        def _og(prop):
            m = soup.find("meta", property=prop)
            return m.get("content") if m and m.get("content") else None
        og_title, og_desc, og_image = _og("og:title"), _og("og:description"), _og("og:image")
        if og_image:
            listing.image = og_image

        desc_el = soup.select_one(".section-description--content, .description, [class*='description']")
        description = desc_el.get_text(" ", strip=True) if desc_el else ""

        low = html.lower()
        if "no está disponible" in low or "no disponible" in low and "aviso" in low:
            listing.status = "no disponible"
        else:
            listing.status = listing.status or "activa"

        listing.description = " | ".join(
            x for x in [og_title, listing.neighbourhood_raw, listing.address, specs, description, og_desc] if x
        )
        return listing
```

- [ ] **Step 5: Correr el test hasta verde**

Run: `python -m pytest tests/test_argenprop.py -v`
Expected: PASS. Si `parse_search` falla, ajustá los selectores a los del fixture real y re-corré.

- [ ] **Step 6: Commit**

```bash
git add scraprop/sources/argenprop.py tests/test_argenprop.py tests/fixtures/argenprop_search.html tests/fixtures/argenprop_detail.html
git commit -m "feat(sources): adapter Argenprop con parsing fail-open"
```

---

## Task 6: Adapter de Zonaprop

**Files:**
- Modify: `scraprop/sources/zonaprop.py` (completar el stub)
- Create: `tests/fixtures/zonaprop_search.html`, `tests/fixtures/zonaprop_detail.html`
- Create: `tests/test_zonaprop.py`

**Interfaces:**
- Produces: `Zonaprop` con `id_from_url` (`ZP-<n>`), `search_urls`, `parse_search`, `parse_detail`.

> **Riesgo:** Zonaprop usa anti-bot agresivo (Cloudflare/DataDome). Si `BrowserSession().get()` devuelve challenge/vacío al bajar el fixture, documentá el bloqueo y dejá el adapter implementado igual (parseará cuando la sesión funcione). El pipeline ya detecta búsquedas bloqueadas y avisa por Telegram.

- [ ] **Step 1: Bajar fixtures reales**

```bash
python - <<'PY'
from scraprop.fetch import BrowserSession
search = "https://www.zonaprop.com.ar/departamentos-venta-belgrano.html"
with BrowserSession() as s:
    html = s.get(search)
    open("tests/fixtures/zonaprop_search.html", "w", encoding="utf-8").write(html or "")
    detail = "https://www.zonaprop.com.ar/propiedades/<slug>-<ID>.html"
    open("tests/fixtures/zonaprop_detail.html", "w", encoding="utf-8").write(s.get(detail) or "")
print("ok", len(html or ""))
PY
```

Confirmá en el HDML guardado los selectores (Zonaprop usa `[data-qa="posting PROPERTY"]` para cards, `[data-qa="POSTING_CARD_PRICE"]`, `[data-qa="POSTING_CARD_FEATURES"]`, `[data-qa="POSTING_CARD_LOCATION"]`) y el patrón de id (`-<digits>.html`).

- [ ] **Step 2: Escribir el test (`tests/test_zonaprop.py`)**

```python
from pathlib import Path

import pytest

from scraprop.sources.zonaprop import Zonaprop
from scraprop.models import Listing

FIX = Path(__file__).parent / "fixtures"


def test_id_from_url():
    zp = Zonaprop()
    assert zp.id_from_url("https://www.zonaprop.com.ar/propiedades/depto-belgrano-49876543.html") == "ZP-49876543"
    assert zp.id_from_url("https://www.zonaprop.com.ar/departamentos-venta-belgrano.html") is None


def test_parse_search_extracts_cards():
    zp = Zonaprop()
    html = (FIX / "zonaprop_search.html").read_text(encoding="utf-8")
    if "captcha" in html.lower() or len(html) < 2000:
        pytest.skip("fixture bloqueado por anti-bot; ver riesgo en el plan")
    listings = zp.parse_search(html, "https://www.zonaprop.com.ar/departamentos-venta-belgrano.html")
    assert all(l.listing_id.startswith("ZP-") for l in listings)


def test_parse_detail_enriches():
    zp = Zonaprop()
    html = (FIX / "zonaprop_detail.html").read_text(encoding="utf-8")
    if len(html) < 2000:
        pytest.skip("fixture bloqueado por anti-bot")
    l = Listing(source="zonaprop", listing_id="ZP-1", url="https://www.zonaprop.com.ar/x-1.html")
    l = zp.parse_detail(html, l)
    assert l.description is not None
```

- [ ] **Step 3: Correr el test para verlo fallar**

Run: `python -m pytest tests/test_zonaprop.py -v`
Expected: FAIL (o SKIP si el fixture quedó bloqueado — en ese caso implementá igual el Step 4 y confiá en los selectores documentados).

- [ ] **Step 4: Implementar `Zonaprop`**

```python
"""Adapter de Zonaprop (venta). Anti-bot agresivo: ver riesgo en el plan."""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .. import config
from ..models import Listing
from .base import SourceAdapter

_ID_RE = re.compile(r"-(\d+)\.html")
_M2_RE = re.compile(r"(\d+)\s*m")
_AMB_RE = re.compile(r"(\d+)\s*amb")
_NUM_RE = re.compile(r"[\d.]+")


def _to_int(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = _NUM_RE.search(text.replace(".", ""))
    return int(m.group()) if m else None


class Zonaprop(SourceAdapter):
    name = "zonaprop"
    hostnames = ("zonaprop.com.ar",)
    base = "https://www.zonaprop.com.ar"
    search_wait_selector = '[data-qa="posting PROPERTY"], .postingCard, [data-posting-type]'
    detail_wait_selector = '[data-qa="POSTING_CARD_PRICE"], h1, .title-type-sup'

    def id_from_url(self, url: str) -> Optional[str]:
        m = _ID_RE.search(url or "")
        return f"ZP-{m.group(1)}" if m else None

    def search_urls(self) -> list[str]:
        return [u for u in (config.load_search_urls() or []) if "zonaprop.com.ar" in u]

    def _card_to_listing(self, card) -> Optional[Listing]:
        link = card.select_one('a[href*="-"][href$=".html"], a[data-qa="POSTING_CARD_DESCRIPTION"]')
        href = link.get("href") if link else (card.get("data-to-posting") or "")
        if not href:
            return None
        url = self.base + href if href.startswith("/") else href
        lid = self.id_from_url(url)
        if not lid:
            return None
        listing = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])
        if link:
            listing.title = link.get_text(strip=True) or None

        price = card.select_one('[data-qa="POSTING_CARD_PRICE"], .postingPrices-module__price')
        if price:
            txt = price.get_text(" ", strip=True)
            listing.currency = "USD" if ("U$S" in txt or "USD" in txt or "US$" in txt) else "ARS"
            listing.price = float(_to_int(txt) or 0) or None

        feats = card.select_one('[data-qa="POSTING_CARD_FEATURES"]')
        if feats:
            t = feats.get_text(" ", strip=True).lower()
            m2 = _M2_RE.search(t)
            if m2:
                listing.surface_m2 = int(m2.group(1))
            amb = _AMB_RE.search(t)
            if amb:
                listing.rooms = int(amb.group(1))

        loc = card.select_one('[data-qa="POSTING_CARD_LOCATION"], .postingLocations-module__location-text')
        if loc:
            listing.neighbourhood_raw = loc.get_text(" ", strip=True)
        img = card.select_one("img")
        if img:
            listing.image = img.get("data-src") or img.get("src")
        return listing

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        soup = BeautifulSoup(html, "lxml")
        out: dict[str, Listing] = {}
        skipped = 0
        for card in soup.select('[data-qa="posting PROPERTY"], .postingCard, [data-posting-type]'):
            listing = self._card_to_listing(card)
            if not listing or listing.listing_id in out:
                continue
            if config.ML_EXCLUDE_EMPRENDIMIENTOS:
                blob = f"{listing.title or ''} {card.get_text(' ', strip=True)} {listing.url}"
                if config.is_emprendimiento(blob):
                    skipped += 1
                    continue
            out[listing.listing_id] = listing
        if skipped:
            print(f"  ⊘ {skipped} emprendimientos excluidos (zonaprop)")
        if not out:
            for a in soup.select('a[href$=".html"]'):
                url = a["href"]
                url = self.base + url if url.startswith("/") else url
                lid = self.id_from_url(url)
                if lid and lid not in out:
                    out[lid] = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])
        return list(out.values())

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        soup = BeautifulSoup(html, "lxml")
        h1 = soup.select_one("h1, .title-type-sup")
        if h1:
            listing.title = h1.get_text(strip=True)

        price = soup.select_one('[data-qa="POSTING_CARD_PRICE"], .price-value, [class*="price"]')
        if price and not listing.price:
            txt = price.get_text(" ", strip=True)
            listing.currency = "USD" if ("U$S" in txt or "USD" in txt or "US$" in txt) else (listing.currency or "ARS")
            listing.price = float(_to_int(txt) or 0) or None

        specs = " ".join(el.get_text(" ", strip=True)
                         for el in soup.select('.section-icon-features li, [class*="feature"] li, ul li')).lower()
        if not listing.surface_m2:
            m2 = re.search(r"(\d+)\s*m", specs)
            if m2:
                listing.surface_m2 = int(m2.group(1))
        if not listing.rooms:
            amb = _AMB_RE.search(specs)
            if amb:
                listing.rooms = int(amb.group(1))

        def _og(prop):
            m = soup.find("meta", property=prop)
            return m.get("content") if m and m.get("content") else None
        og_title, og_desc, og_image = _og("og:title"), _og("og:description"), _og("og:image")
        if og_image:
            listing.image = og_image

        desc_el = soup.select_one('[class*="description"], #reactDescription, .section-description')
        description = desc_el.get_text(" ", strip=True) if desc_el else ""

        listing.status = listing.status or "activa"
        listing.description = " | ".join(
            x for x in [og_title, listing.neighbourhood_raw, listing.address, specs, description, og_desc] if x
        )
        return listing
```

- [ ] **Step 5: Correr el test hasta verde (o skip documentado)**

Run: `python -m pytest tests/test_zonaprop.py -v`
Expected: PASS (o SKIP si el fixture quedó bloqueado por anti-bot).

- [ ] **Step 6: Commit**

```bash
git add scraprop/sources/zonaprop.py tests/test_zonaprop.py tests/fixtures/zonaprop_search.html tests/fixtures/zonaprop_detail.html
git commit -m "feat(sources): adapter Zonaprop (best-effort anti-bot)"
```

---

## Task 7: Documentación de contexto + ejemplos multi-portal

**Files:**
- Create: `CLAUDE.md`
- Create: `docs/ARCHITECTURE.md`
- Modify: `searches.example.txt`
- Modify: `requirements.txt` (nota de dev deps) — opcional

**Interfaces:** ninguna (docs).

- [ ] **Step 1: `searches.example.txt` — ejemplos multi-portal**

Agregar al final del archivo:

```
# --- Otros portales (ruteo automático por dominio) ---
# Argenprop (venta):
# https://www.argenprop.com/departamento-venta-barrio-belgrano
# Zonaprop (venta):
# https://www.zonaprop.com.ar/departamentos-venta-belgrano.html
```

- [ ] **Step 2: Crear `CLAUDE.md`**

```markdown
# scraprop — guía para Claude

Monitor de compra de propiedades: scrapea portales AR (MercadoLibre, Argenprop,
Zonaprop), puntúa con LLM según reglas de compra y avisa por Telegram.

## Arquitectura (una pantalla)
- `scraprop/config.py` — SSOT de reglas de negocio (precio, superficie, barrios,
  scoring, emprendimientos) + settings (.env). **Cambiá las reglas acá.**
- `scraprop/sources/` — adapters por portal (`base.py` define el contrato;
  `__init__.py` rutea por dominio con `adapter_for_url`). Sumar un portal = un
  adapter nuevo + pegar sus URLs en `searches.txt`.
- `scraprop/fetch.py` — browser stealth (patchright) con sesión persistida.
- `scraprop/scorer.py` — Gemini + filtros duros + scoring (fallback heurístico).
- `scraprop/dedup.py` + `db.py` — dedup por id y por `content_signature`
  (cross-portal) + histórico SQLite.
- `scraprop/notify.py` — Telegram (alerta por propiedad + digest top-5).
- `scraprop/pipeline.py` — orquesta una pasada y el digest.

## Comandos
- `python -m scraprop login` — iniciar sesión en ML (una vez).
- `python -m scraprop --dry-run --limit 5` — prueba sin notificar/persistir.
- `python -m scraprop` — corrida real.
- `python -m scraprop digest` — top-5 por Telegram (no repite entre días).
- `python -m scraprop add --html Favoritos.html` — ingerir favoritos.
- `python -m pytest -v` — tests.

## Gotchas
- **Anti-bot:** ML y sobre todo Zonaprop bloquean. Se usa patchright + sesión.
  Si todas las búsquedas se bloquean, el pipeline avisa por Telegram (re-login).
- **Digest:** usa `digested_at` para no repetir; completa a 5 con relleno del
  inventario; "sin novedades" solo si no hay nada.
- **Dedup cross-portal:** `content_signature(barrio,precio,m²,amb)` agrupa la
  misma propiedad publicada en varios portales.
- **Fechas:** los portales no exponen fecha de publicación; la frescura se
  aproxima con el backfill silencioso de la primera corrida.
```

- [ ] **Step 3: Crear `docs/ARCHITECTURE.md`**

```markdown
# Arquitectura de scraprop

## Flujo de una pasada (`pipeline.run`)

```
searches.txt (URLs multi-portal)
      │  adapter_for_url() rutea por hostname
      ▼
[MercadoLibre | Argenprop | Zonaprop].search_urls / parse_search
      │  cards → Listing (fail-open)
      ▼
prefiltro barato (precio/superficie) + dedup (has_id / has_signature)
      ▼
parse_detail (enriquece) → descarta emprendimientos
      ▼
scorer.evaluate (Gemini + filtros duros + scoring /10)
      ▼
notify.send (alerta por propiedad)  +  db.upsert / CSV
```

## Digest diario (`pipeline.digest`)
1. `db.top_undigested(n)` — mejores passed no enviadas.
2. Si faltan, `db.top_digested_fill(...)` — relleno con mejores ya vistas.
3. `notify.format_top5(rows, n_new)` — 🆕 marca las nuevas; vacío = sin novedades.
4. `db.mark_digested(new_ids)` — no se repiten entre días.

## Módulos
| Módulo | Responsabilidad |
|---|---|
| `config.py` | Reglas de negocio + settings + `is_emprendimiento` (SSOT) |
| `sources/base.py` | Contrato `SourceAdapter` (`hostnames`, `id_from_url`, parse_*) |
| `sources/__init__.py` | Registry + `adapter_for_url` (ruteo por dominio) |
| `sources/mercadolibre.py` / `argenprop.py` / `zonaprop.py` | Adapters por portal |
| `fetch.py` | Browser stealth + sesión |
| `scorer.py` | LLM + reglas → `ScoreResult` |
| `dedup.py` / `db.py` | Identidad + firma + SQLite (incl. `digested_at`) |
| `notify.py` | Telegram |
| `pipeline.py` | Orquestación (`run`, `digest`, `ingest*`) |

## Sumar un portal nuevo
1. Crear `sources/<portal>.py` implementando `SourceAdapter` (con `hostnames`,
   `id_from_url` prefijado, `parse_search`, `parse_detail` fail-open).
2. Registrarlo en `SOURCES` (`sources/__init__.py`).
3. Pegar sus URLs de búsqueda en `searches.txt`.
```

- [ ] **Step 4: Verificar que la doc no rompa nada**

Run: `python -m pytest -v`
Expected: PASS (docs no afectan tests).

- [ ] **Step 5: Commit**

```bash
git add CLAUDE.md docs/ARCHITECTURE.md searches.example.txt
git commit -m "docs: CLAUDE.md + ARCHITECTURE + ejemplos multi-portal"
```

---

## Task 8: Verificación integral y cierre

**Files:** ninguno (verificación).

- [ ] **Step 1: Suite completa**

Run: `python -m pytest -v`
Expected: PASS (con posibles SKIP en Zonaprop si el anti-bot bloqueó el fixture).

- [ ] **Step 2: Digest no repite (prueba manual)**

Con la DB real (o una de prueba con datos), correr dos veces:

```bash
python -m scraprop digest
python -m scraprop digest
```

Expected: la segunda corrida NO repite las propiedades de la primera (o marca "sin novedades" / rellena con vistas). Confirmar en el mensaje de Telegram / stdout (`N nuevas + M relleno`).

- [ ] **Step 3: Ruteo multi-portal (dry-run)**

Poné una URL de cada portal en `searches.txt` y corré:

```bash
python -m scraprop --dry-run --limit 3
```

Expected: el log muestra las 3 URLs ruteadas al adapter correcto y cards parseadas; ninguna URL "sin adapter" para dominios conocidos.

- [ ] **Step 4: Merge de la rama**

Seguí la skill `superpowers:finishing-a-development-branch` para decidir merge/PR/cleanup de `refactor/telegram-y-fuentes`.

---

## Self-Review (completado)

- **Cobertura del spec:** digest sin repetición (Task 1-3) ✓; relleno + sin novedades (Task 2-3) ✓; alertas inmediatas verificadas (Task 8 Step 3) ✓; Argenprop (Task 5) ✓; Zonaprop (Task 6) ✓; ruteo por dominio + dedup cross-portal (Task 4) ✓; docs (Task 7) ✓.
- **Placeholders:** los fixtures HTML y algunos selectores dependen de HTML real (Argenprop/Zonaprop) — se resuelven bajando el fixture en el Step 1 de cada tarea y ajustando selectores; es el enfoque correcto para markup vivo, no un placeholder de plan.
- **Consistencia de tipos:** `top_undigested`/`top_digested_fill`/`mark_digested` (Task 1) usadas con esas firmas en Task 3; `format_top5(rows, n_new)` (Task 2) usada así en Task 3; `adapter_for_url`/`id_from_url`/`hostnames` (Task 4) usadas en Task 5-6.
```
