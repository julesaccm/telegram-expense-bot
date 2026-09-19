"""
Pruebas de src/extraction/dates.py — parseo/validación de fechas (Fase D)
y cálculo de "hoy"/"ayer" en zona horaria de México (no UTC).

Ejecutar con:
    PYTHONPATH=src pytest tests/test_dates.py -v
"""

import sys
import os
from datetime import timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction.dates import (  # noqa: E402
    parse_fecha_argumento,
    hoy_mexico,
    fecha_hoy_iso,
    fecha_ayer_iso,
    inicio_semana_iso,
    inicio_mes_iso,
    inicio_anio_iso,
)


def test_fecha_valida_formato_con_ceros():
    fecha, error = parse_fecha_argumento("03/09/2026")
    assert fecha == "2026-09-03"
    assert error is None


def test_fecha_valida_sin_ceros():
    fecha, error = parse_fecha_argumento("3/9/2026")
    assert fecha == "2026-09-03"
    assert error is None


def test_dia_inexistente_en_el_mes():
    fecha, error = parse_fecha_argumento("31/02/2026")  # febrero no tiene 31
    assert fecha is None
    assert "no existe" in error.lower()


def test_dia_fuera_de_rango():
    fecha, error = parse_fecha_argumento("32/01/2026")
    assert fecha is None
    assert "no existe" in error.lower()


def test_formato_no_reconocido():
    fecha, error = parse_fecha_argumento("no es una fecha")
    assert fecha is None
    assert "formato" in error.lower()


def test_formato_iso_no_se_acepta():
    # Solo se acepta DD/MM/AAAA, no YYYY-MM-DD (evita ambigüedad).
    fecha, error = parse_fecha_argumento("2026-09-03")
    assert fecha is None


def test_fecha_futura_se_rechaza():
    fecha, error = parse_fecha_argumento("01/01/2099")
    assert fecha is None
    assert "futura" in error.lower()


def test_fecha_de_hoy_es_valida():
    hoy_str = hoy_mexico().strftime("%d/%m/%Y")
    fecha, error = parse_fecha_argumento(hoy_str)
    assert fecha == hoy_mexico().strftime("%Y-%m-%d")
    assert error is None


def test_fecha_de_ayer_coincide_con_hoy_menos_un_dia():
    esperado = (hoy_mexico() - timedelta(days=1)).strftime("%Y-%m-%d")
    assert fecha_ayer_iso() == esperado


def test_hoy_usa_zona_horaria_de_mexico_no_utc():
    """
    El caso que motivó este módulo: cerca de medianoche UTC (6pm-12am
    hora de México), fecha_hoy_iso() debe seguir reportando el día de
    México, no el de UTC (que ya sería "mañana").
    """
    import datetime as dt
    from zoneinfo import ZoneInfo

    # Simula las 11pm hora de México del 14 de septiembre -> en UTC ya
    # serían las 5am del 15 de septiembre (día distinto).
    momento_mexico = dt.datetime(2026, 9, 14, 23, 0, tzinfo=ZoneInfo("America/Mexico_City"))

    with patch("extraction.dates.datetime") as mock_datetime:
        mock_datetime.now.return_value = momento_mexico
        mock_datetime.side_effect = lambda *a, **kw: dt.datetime(*a, **kw)
        assert fecha_hoy_iso() == "2026-09-14"  # sigue siendo 14, no 15


# --- Fase E: inicio de periodo (semana/mes/año) ---

def test_inicio_semana_es_lunes():
    inicio = inicio_semana_iso()
    hoy = hoy_mexico()
    lunes_esperado = (hoy - timedelta(days=hoy.weekday())).strftime("%Y-%m-%d")
    assert inicio == lunes_esperado


def test_inicio_semana_nunca_es_posterior_a_hoy():
    assert inicio_semana_iso() <= fecha_hoy_iso()


def test_inicio_mes_es_dia_1():
    assert inicio_mes_iso() == hoy_mexico().strftime("%Y-%m-01")


def test_inicio_anio_es_1_de_enero():
    assert inicio_anio_iso() == hoy_mexico().strftime("%Y-01-01")


def test_orden_de_periodos_semana_mes_anio():
    # El inicio de año siempre es <= inicio de mes <= inicio de semana <= hoy.
    assert inicio_anio_iso() <= inicio_mes_iso() <= inicio_semana_iso() <= fecha_hoy_iso()
