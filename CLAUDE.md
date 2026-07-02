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
