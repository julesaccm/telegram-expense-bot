"""
Pruebas del motor de extracción de gastos (src/extraction/parser.py).

Estas pruebas solo cubren la ruta de reglas/regex, que no depende de
ningún servicio externo (AWS, Google, LLM). El respaldo LLM se valida
manualmente (ver docs/fases/fase-09-pruebas.md).

Ejecutar con:
    PYTHONPATH=src pytest tests/         (Linux/Mac)
    $env:PYTHONPATH="src"; pytest tests/ (Windows PowerShell)
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction.parser import extract_expense  # noqa: E402


def test_monto_simple_con_signo_pesos():
    result = extract_expense("Almuerzo $15")
    assert result is not None
    assert result["amount"] == 15.0
    assert result["category"] == "Comida"


def test_monto_con_palabra_pesos_sin_signo():
    result = extract_expense("Uber 80 pesos")
    assert result is not None
    assert result["amount"] == 80.0
    assert result["category"] == "Transporte"


def test_monto_decimal_con_coma():
    result = extract_expense("Cafecito 15,50")
    assert result is not None
    assert result["amount"] == 15.5


def test_categoria_por_defecto_cuando_no_hay_palabra_clave():
    result = extract_expense("Cosa random 100")
    assert result is not None
    assert result["category"] == "Otros"


def test_categoria_salud():
    result = extract_expense("Farmacia 230")
    assert result is not None
    assert result["category"] == "Salud"


def test_categoria_servicios():
    result = extract_expense("Pago de luz 450")
    assert result is not None
    assert result["category"] == "Servicios"


def test_sin_monto_regresa_none_cuando_llm_esta_apagado():
    # LLM_FALLBACK_ENABLED no está seteado en este entorno de pruebas -> debe
    # regresar None en vez de intentar llamar al LLM.
    os.environ.pop("LLM_FALLBACK_ENABLED", None)
    result = extract_expense("hola, ¿cómo estás?")
    assert result is None


def test_descripcion_conserva_el_texto_original():
    result = extract_expense("Cine con amigos $120")
    assert result is not None
    assert result["description"] == "Cine con amigos $120"
