# `src/reports/summary.py`

Agregación de gastos para `/resumen` (Fase E). Función pura, sin
dependencias externas.

## `summarize(rows: list, fecha_inicio: str, fecha_fin: str) -> dict`
Filtra `rows` (formato `[fecha, monto, categoria, descripcion,
metodo_pago]`, igual a como las regresa `sheets_client.get_all_rows`) al
rango `[fecha_inicio, fecha_fin]` inclusive — comparación directa de
strings `"YYYY-MM-DD"` (válida gracias al formato ISO, sin parsear a
`datetime`). Tolera filas de 4 columnas (registros de antes de la Fase
C3, sin método de pago): se cuentan en el total y por categoría, no en
el desglose por método de pago.

Regresa:
```python
{
    "total": float,
    "cantidad": int,
    "por_categoria": {categoria: {"total": float, "cantidad": int}, ...},
    "por_metodo_pago": {metodo: float, ...},
}
```

## Pruebas
`tests/test_summary.py` — 8 casos.
