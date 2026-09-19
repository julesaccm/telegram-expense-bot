"""
Agregación de gastos para /resumen (Fase E): filtra filas del Sheet por
rango de fechas y las agrupa por categoría y por método de pago.

Función pura, sin dependencias externas — fácil de probar sin mocks.
"""


def summarize(rows: list, fecha_inicio: str, fecha_fin: str) -> dict:
    """
    Filtra `rows` (formato [fecha, monto, categoria, descripcion,
    metodo_pago], igual a como las regresa
    sheets.sheets_client.get_all_rows) al rango [fecha_inicio, fecha_fin]
    inclusive. Las fechas son strings "YYYY-MM-DD" — comparables
    directamente como texto gracias al formato ISO, sin necesidad de
    parsear a un objeto de fecha.

    Filas más cortas de lo esperado (registros viejos sin método de pago)
    se manejan con tolerancia: faltante = no se cuenta en el desglose por
    método de pago, pero sí en el total y por categoría.

    Regresa:
    {
        "total": float,
        "cantidad": int,
        "por_categoria": {categoria: {"total": float, "cantidad": int}, ...},
        "por_metodo_pago": {metodo: float, ...},
    }
    """
    total = 0.0
    cantidad = 0
    por_categoria: dict = {}
    por_metodo_pago: dict = {}

    for row in rows:
        if not row:
            continue

        fecha = row[0] if len(row) > 0 else ""
        if not fecha or not (fecha_inicio <= fecha <= fecha_fin):
            continue

        try:
            monto = float(row[1]) if len(row) > 1 and row[1] != "" else 0.0
        except (TypeError, ValueError):
            monto = 0.0

        categoria = row[2] if len(row) > 2 and row[2] else "(sin categoría)"
        metodo_pago = row[4] if len(row) > 4 and row[4] else None

        total += monto
        cantidad += 1

        cat_stats = por_categoria.setdefault(categoria, {"total": 0.0, "cantidad": 0})
        cat_stats["total"] += monto
        cat_stats["cantidad"] += 1

        if metodo_pago:
            por_metodo_pago[metodo_pago] = por_metodo_pago.get(metodo_pago, 0.0) + monto

    return {
        "total": total,
        "cantidad": cantidad,
        "por_categoria": por_categoria,
        "por_metodo_pago": por_metodo_pago,
    }
