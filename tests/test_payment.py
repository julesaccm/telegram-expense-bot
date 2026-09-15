"""
Pruebas de src/extraction/payment.py — detección y normalización de
método de pago (Fase C3). Funciones puras, sin dependencias externas.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_payment.py -v
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction.payment import detect_payment_method, normalize_payment_answer  # noqa: E402


def test_detecta_tarjeta_explicita():
    assert detect_payment_method("Almuerzo con tarjeta $15") == "Tarjeta"


def test_detecta_efectivo_explicito():
    assert detect_payment_method("Uber en efectivo 80") == "Efectivo"


def test_sin_mencion_regresa_none():
    assert detect_payment_method("Cena $300") is None


def test_detecta_variantes_de_tarjeta():
    assert detect_payment_method("pagué con débito") == "Tarjeta"
    assert detect_payment_method("pagué con credito") == "Tarjeta"
    assert detect_payment_method("pagué con card") == "Tarjeta"


def test_detecta_variantes_de_efectivo():
    assert detect_payment_method("pagué en cash") == "Efectivo"
    assert detect_payment_method("de contado") == "Efectivo"


def test_ignora_puntuacion_pegada():
    assert detect_payment_method("Efectivo.") == "Efectivo"
    assert detect_payment_method("tarjeta,") == "Tarjeta"


def test_normalize_payment_answer_respuesta_directa():
    assert normalize_payment_answer("efectivo") == "Efectivo"
    assert normalize_payment_answer("Tarjeta") == "Tarjeta"
    assert normalize_payment_answer("TARJETA") == "Tarjeta"


def test_normalize_payment_answer_no_reconocido():
    assert normalize_payment_answer("no sé") is None
    assert normalize_payment_answer("") is None
