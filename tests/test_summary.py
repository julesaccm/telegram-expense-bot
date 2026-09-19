"""
Pruebas de src/reports/summary.py — agregación de gastos para /resumen
(Fase E). Función pura, sin dependencias externas.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_summary.py -v
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from reports.summary import summarize  # noqa: E402


def _rows():
    return [
        ["2026-09-01", 100.0, "Comida", "Almuerzo", "Efectivo"],
        ["2026-09-02", 50.0, "Transporte", "Uber", "Tarjeta"],
        ["2026-09-05", 200.0, "Comida", "Cena", "Tarjeta"],
        ["2026-08-15", 999.0, "Comida", "Fuera de rango", "Efectivo"],  # mes distinto
    ]


def test_filtra_por_rango_de_fechas():
    resultado = summarize(_rows(), "2026-09-01", "2026-09-30")
    assert resultado["cantidad"] == 3  # la de agosto queda fuera
    assert resultado["total"] == 350.0


def test_rango_exclusivo_por_fuera_no_se_cuenta():
    resultado = summarize(_rows(), "2026-09-03", "2026-09-30")
    assert resultado["cantidad"] == 1  # solo la del 5 de septiembre
    assert resultado["total"] == 200.0


def test_agrupa_por_categoria():
    resultado = summarize(_rows(), "2026-09-01", "2026-09-30")
    assert resultado["por_categoria"]["Comida"]["total"] == 300.0
    assert resultado["por_categoria"]["Comida"]["cantidad"] == 2
    assert resultado["por_categoria"]["Transporte"]["total"] == 50.0
    assert resultado["por_categoria"]["Transporte"]["cantidad"] == 1


def test_agrupa_por_metodo_de_pago():
    resultado = summarize(_rows(), "2026-09-01", "2026-09-30")
    assert resultado["por_metodo_pago"]["Efectivo"] == 100.0
    assert resultado["por_metodo_pago"]["Tarjeta"] == 250.0


def test_sin_gastos_en_el_rango():
    resultado = summarize(_rows(), "2020-01-01", "2020-01-31")
    assert resultado["cantidad"] == 0
    assert resultado["total"] == 0.0
    assert resultado["por_categoria"] == {}
    assert resultado["por_metodo_pago"] == {}


def test_fila_sin_metodo_de_pago_cuenta_en_total_no_en_desglose_de_pago():
    rows = [["2026-09-01", 100.0, "Comida", "Almuerzo"]]  # registro viejo, 4 columnas
    resultado = summarize(rows, "2026-09-01", "2026-09-30")
    assert resultado["cantidad"] == 1
    assert resultado["total"] == 100.0
    assert resultado["por_metodo_pago"] == {}  # nada que agrupar


def test_lista_vacia_no_truena():
    resultado = summarize([], "2026-09-01", "2026-09-30")
    assert resultado["cantidad"] == 0
    assert resultado["total"] == 0.0


def test_fila_vacia_se_ignora():
    rows = [[], ["2026-09-01", 100.0, "Comida", "Almuerzo", "Efectivo"]]
    resultado = summarize(rows, "2026-09-01", "2026-09-30")
    assert resultado["cantidad"] == 1
