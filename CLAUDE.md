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
  Cada fuente declara `content_markers`; `fetch._looks_blocked` valida contra
  los de esa fuente (no marca "bloqueado" un portal por no tener markup de ML).
  - **Argenprop:** anda anónimo/headless sin problema.
  - **Zonaprop:** Cloudflare suele bloquear el browser **headless/anónimo**
    (sirve una interstitial de ~27KB sin listings). Para que ande, corré
    headful (`SCRAPROP_HEADFUL=1`) o apuntá a tu perfil de Chrome real
    (`SCRAPROP_CHROME_PROFILE`, ver README). Si Zonaprop queda bloqueado, ML y
    Argenprop siguen andando: el aviso de fallo solo salta si se bloquean TODAS.
- **Windows/consola:** los `print` con emoji pueden romper con cp1252. En cron
  redirigí a log y/o seteá `PYTHONIOENCODING=utf-8`.
- **Digest:** usa `digested_at` para no repetir; completa a 5 con relleno del
  inventario; "sin novedades" solo si no hay nada.
- **Dedup cross-portal:** `content_signature(barrio,precio,m²,amb)` agrupa la
  misma propiedad publicada en varios portales.
- **Fechas:** los portales no exponen fecha de publicación; la frescura se
  aproxima con el backfill silencioso de la primera corrida.
