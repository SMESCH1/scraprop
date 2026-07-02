# Refactor scraprop: fix de Telegram + nuevas fuentes (Zonaprop / Argenprop)

**Fecha:** 2026-07-02
**Alcance:** quirúrgico — arreglar los bugs de notificación y sumar dos portales, respetando la arquitectura actual (adapters de fuente, pipeline, scorer, notify).

## Problema

Dos bugs en la capa de notificación por Telegram:

1. **Manda la misma publicación repetida días seguidos.** El `digest` diario (cron 9:00) hace `db.top(5)` ordenado por score y **no registra qué ya envió**. Como el inventario cambia poco, la propiedad mejor puntuada se reenvía todos los días.
2. **En vez de un listado de 5, manda 1.** El digest usa `db.top(5, only_passed=True)`, que solo trae propiedades con `passed=1`. Los filtros duros son estrictos y pocas pasan; el fallback a `only_passed=False` solo se dispara con **cero** resultados (`if not rows`), así que con exactamente 1 que pasa, manda 1.

Además, se quieren sumar más orígenes de propiedades en venta en Argentina: **Zonaprop** y **Argenprop**.

## Objetivos

- Digest diario = **top-5 de las mejores no enviadas todavía**, que nunca repite entre días.
- Si hay menos de 5 nuevas, **completar con las siguientes mejores del inventario** (ya vistas). Si no hay literalmente nada, mandar **"sin novedades"**.
- Mantener **ambas** vías: alertas inmediatas por propiedad (sin repetir) + digest diario.
- Sumar **Zonaprop** y **Argenprop** como adapters, con dedup cross-portal.
- Documentar el contexto del proyecto (`CLAUDE.md` + `docs/ARCHITECTURE.md`).

## No-objetivos (YAGNI)

- No se reescribe la arquitectura ni se separan capas nuevas (scope quirúrgico).
- No se agrega config por-barrio para los portales nuevos: la zona la define la URL pegada en `searches.txt`.
- No se agregan Properati / inmobiliarias directas (pueden venir después como adapters adicionales).

## Diseño

### 1. Digest sin repetición (`db.py`, `pipeline.py`, `notify.py`)

**Schema:** agregar columna `digested_at TEXT` (nullable) a `properties`. Migración idempotente vía `ALTER TABLE ... ADD COLUMN` protegido (ignorar error si ya existe), porque `executescript` con `CREATE TABLE IF NOT EXISTS` no agrega columnas a tablas viejas.

**Selección del digest** (`pipeline.digest`):
1. `nuevas` = `db.top_undigested(n)` → `WHERE passed=1 AND status disponible AND digested_at IS NULL ORDER BY score DESC, price_usd ASC LIMIT n`.
2. Si `len(nuevas) < n`: completar con `db.top_digested_fill(n - len(nuevas), exclude_ids=…)` → mismas condiciones pero `digested_at IS NOT NULL`, para rellenar con las mejores ya vistas. Estas van marcadas visualmente como "ya vista" (sin badge de nuevo) y **no** se re-marcan.
3. Combinar (nuevas primero). Si el total es 0 → mandar `"🏆 TOP 5\n\nSin novedades por ahora."`.
4. Enviar. Marcar **solo las `nuevas`** con `digested_at = now` (`db.mark_digested(ids)`).

**`notify.format_top5`:** distinguir nuevas (p. ej. prefijo `🆕`) de las de relleno (sin prefijo). Sin cambios de fondo en el layout de tabla + botones inline.

### 2. Alertas inmediatas sin repetición

Diagnóstico: las alertas inmediatas ya están protegidas por `db.has_id` (una propiedad ya persistida no se reprocesa) y por el flag `notified`. El bug de repetición real es el digest (arriba). Acción: **verificar** que no haya doble-envío dentro de una misma pasada y que `should_notify` respete `notified`. No se espera cambio de código; si la verificación revela un hueco, se corrige puntualmente.

### 3. Nuevas fuentes: Zonaprop y Argenprop

**Ruteo por dominio.** `searches.txt` pasa a aceptar URLs de cualquier portal. El pipeline agrupa cada URL con el adapter cuyo hostname matchea, en vez de asumir que todas las URLs son de un solo adapter.

- `sources/base.py`: agregar `hostnames: tuple[str, ...]` (dominios que maneja el adapter) y un helper `id_from_url(url) -> Optional[str]`.
- `sources/__init__.py`: `SOURCES` como registry; función `adapter_for_url(url)` que elige por hostname.
- `pipeline.run`: en vez de `for source in SOURCES: for url in source.search_urls()`, leer todas las URLs (`config.load_search_urls()`), agrupar por adapter y correr cada grupo. Si una URL no matchea ningún adapter, se loguea y se saltea.

**Adapters nuevos** (`sources/zonaprop.py`, `sources/argenprop.py`), mismo contrato que ML:
- `name`, `hostnames`, `search_wait_selector`, `detail_wait_selector`.
- `id_from_url`: id canónico con prefijo por fuente (`ZP-<n>`, `AP-<n>`) para que `db.has_id` y la PK no colisionen entre portales.
- `parse_search(html, url) -> list[Listing]`: extrae cards (título, precio+moneda, m², ambientes, ubicación, imagen, url). Parsing **defensivo/fail-open** como ML: campo que no se puede extraer → `None`, lo resuelve el detalle + LLM.
- `parse_detail(html, listing) -> Listing`: enriquece precio/superficie/ambientes/descripción/imagen/estado. Reusar la filosofía de ML: juntar texto limpio (título + specs + descripción + OG) y dejar que el LLM parsee barrio/exterior/cercanía.
- Emprendimientos: reutilizar `config.is_emprendimiento` sobre título/descr/URL.

**Dedup cross-portal.** `content_signature(barrio, precio, m², ambientes)` ya es agnóstica de fuente. Se sigue usando en el pipeline: si la misma propiedad aparece en dos portales, `db.has_signature` la marca como repost y no se notifica de nuevo. `dedup.listing_id_from_url` se mantiene para ML y se generaliza vía `adapter.id_from_url`.

**Anti-bot (riesgo conocido).**
- Argenprop: anti-bot liviano → objetivo sólido.
- Zonaprop: Cloudflare/DataDome agresivo → best-effort con el mismo `patchright` stealth + sesión. Si aparece challenge/muro, el pipeline lo detecta (búsqueda bloqueada) y avisa por Telegram, igual que ML. Documentar como el punto frágil; puede requerir sesión propia por portal a futuro.

### 4. Documentación de contexto

- `CLAUDE.md` (raíz): guía breve para futuras sesiones — arquitectura en una pantalla, comandos (`login`, `run`, `digest`, `add`), gotchas del anti-bot y de la sesión, ubicación de reglas de negocio (`config.py`).
- `docs/ARCHITECTURE.md`: mapa de módulos + diagrama del flujo del pipeline, extendido del README (incluye el ruteo multi-fuente nuevo).

## Componentes tocados

| Archivo | Cambio |
|---|---|
| `db.py` | columna `digested_at` + migración; `top_undigested`, `top_digested_fill`, `mark_digested` |
| `pipeline.py` | nueva lógica de `digest`; ruteo de URLs por adapter en `run` |
| `notify.py` | `format_top5` distingue nuevas vs relleno; caso "sin novedades" |
| `sources/base.py` | `hostnames`, `id_from_url` |
| `sources/__init__.py` | registry + `adapter_for_url` |
| `sources/zonaprop.py` | adapter nuevo |
| `sources/argenprop.py` | adapter nuevo |
| `dedup.py` | (sin cambio funcional; id ML se mantiene) |
| `CLAUDE.md`, `docs/ARCHITECTURE.md` | docs nuevas |

## Verificación

- **Digest anti-repetición:** correr `python -m scraprop digest` dos veces seguidas → la segunda no repite las de la primera (o marca "sin novedades" / rellena con vistas).
- **Digest completa a 5:** con <5 nuevas, confirmar que rellena con las siguientes mejores.
- **Parsing por portal:** `python -m scraprop --dry-run --limit 3` con URLs de Argenprop y Zonaprop en `searches.txt` → imprime cards parseadas sin notificar ni persistir.
- **Ruteo:** una URL de cada portal en `searches.txt` se rutea al adapter correcto; URL desconocida se saltea con log.
- **Dedup cross-portal:** una propiedad presente en dos portales se notifica una sola vez (segunda queda como repost).

## Riesgos

- **Zonaprop anti-bot:** puede bloquear pese al stealth. Mitigación: detección de muro + aviso; degradar a best-effort sin romper la corrida de los otros portales.
- **Markup cambiante:** selectores de los portales nuevos pueden romperse. Mitigación: parsing fail-open + fallback de links (como ML).
- **Firma de contenido cruzada:** barrios escritos distinto entre portales podrían no matchear la firma. Mitigación: normalización lower/trim ya presente; aceptable para el scope quirúrgico.
