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
