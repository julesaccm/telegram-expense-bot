# Fase E — `/resumen`

## Comando
`/resumen semana | mes | año` (acepta `ano`/`anio` como sinónimos de
`año`, por si el teclado no pone la `ñ`). Desglose por categoría y por
método de pago, para el periodo indicado.

- **Semana**: lunes de la semana actual (hora de México) a hoy.
- **Mes**: día 1 del mes actual a hoy.
- **Año**: 1 de enero del año actual a hoy.

Periodos de calendario (no "últimos 7/30/365 días"), consistente con
cómo la gente piensa "esta semana/mes/año".

## Archivos nuevos
- **`src/reports/summary.py`** — `summarize(rows, fecha_inicio,
  fecha_fin)`, función pura: filtra por rango de fechas (comparación
  directa de strings `"YYYY-MM-DD"`, válida gracias al formato ISO) y
  agrupa por categoría y método de pago. Tolera filas de 4 columnas
  (registros de antes de la Fase C3, sin método de pago).
- **`sheets_client.get_all_rows`** — todas las filas de datos (sin
  encabezado), con `UNFORMATTED_VALUE` para montos numéricos reales.
- **`dates.inicio_semana_iso` / `inicio_mes_iso` / `inicio_anio_iso`** —
  fecha de inicio de cada periodo, hora de México.

## Nota sobre categorías renombradas/eliminadas
El resumen agrupa por el nombre de categoría **tal como está guardado en
cada fila histórica** del Sheet, no por el estado actual de
`/categorias`. Si renombraste "Ocio" a "Entretenimiento" después de
haber registrado gastos como "Ocio", esos gastos viejos van a seguir
apareciendo como "Ocio" en el resumen — es el comportamiento esperado
(no se reescriben filas pasadas, igual que en `/categorias renombrar`).

## Pruebas
- `tests/test_summary.py` — 8 pruebas puras de `summarize()`.
- `tests/test_dates.py` — 5 pruebas nuevas de inicio de periodo.
- `tests/test_resumen_flow.py` — 7 pruebas de integración con `moto`.
