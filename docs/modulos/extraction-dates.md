# `src/extraction/dates.py`

Parseo/validación de fechas para gastos pasados (Fase D: `/ayer`,
`/fecha`), y cálculo de "hoy"/"ayer" en zona horaria de México — no UTC.
Ver `docs/fases/fase-18-fechas-pasadas.md` para el detalle del bug real
que motivó usar México en vez de UTC.

## Constante
- `TIMEZONE = ZoneInfo("America/Mexico_City")`

## Funciones

### `hoy_mexico() -> datetime`
Fecha/hora actual en `America/Mexico_City`.

### `fecha_hoy_iso() -> str`
Fecha de hoy (hora de México) en formato `"YYYY-MM-DD"`. Usado por el
registro normal de gastos (antes usaba UTC).

### `fecha_ayer_iso() -> str`
Fecha de ayer (hora de México), mismo formato. Usado por `/ayer`.

### `inicio_semana_iso()` / `inicio_mes_iso()` / `inicio_anio_iso() -> str`
Fecha de inicio de la semana (lunes)/mes (día 1)/año (1 de enero)
actual, hora de México. Usado por `/resumen` (Fase E).

### `parse_fecha_argumento(text: str) -> tuple[str | None, str | None]`
Parsea un argumento `DD/MM/AAAA` (acepta con o sin ceros a la izquierda).
Regresa `(fecha_iso, error)` — exactamente uno de los dos es `None`:
- Válida y no futura: `("YYYY-MM-DD", None)`
- Formato no reconocido, fecha que no existe (ej. 31 de febrero), o
  fecha futura: `(None, "mensaje explicando por qué")`

Usado por `/fecha`.

## Dependencias
`zoneinfo` (librería estándar de Python desde 3.9) + el paquete
`tzdata` de PyPI (agregado en `requirements.txt` para no depender de que
la imagen de Docker traiga la base de datos de zonas horarias del
sistema operativo).

## Pruebas
`tests/test_dates.py` — 10 casos, incluyendo uno que reproduce
explícitamente (con `unittest.mock`) el bug de UTC que motivó este
módulo.
