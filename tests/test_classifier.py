"""
Pruebas del motor de clasificación (src/extraction/classifier.py).

A diferencia de otras pruebas del proyecto, estas SÍ cargan el modelo
real de spaCy (es_core_news_sm) — es rápido (~1.2s, medido) y es la única
forma de confirmar que el comportamiento lingüístico real es el
esperado, no solo que el código no truena.

Requiere tener instalado, además de requirements-dev.txt:
    pip install spacy==3.8.14
    pip install https://github.com/explosion/spacy-models/releases/download/es_core_news_sm-3.8.0/es_core_news_sm-3.8.0-py3-none-any.whl

Ejecutar con:
    PYTHONPATH=src pytest tests/test_classifier.py -v
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction.classifier import classify, learn  # noqa: E402


def _categories():
    """Diccionario de categorías de prueba, fresco en cada test (no compartido)."""
    return {
        "Comida": ["almuerzo", "restaurante", "cena", "pizza"],
        "Transporte": ["uber", "gasolina", "taxi"],
        "Otros": [],
    }


def test_match_exacto_simple():
    assert classify("Almuerzo 15 pesos", _categories()) == "Comida"


def test_match_es_insensible_a_mayusculas_iniciales():
    # Caso real que motivó pasar el texto a minúsculas antes de procesar:
    # sin ese fix, "Almuerzo" al inicio de oración se etiquetaba mal.
    assert classify("ALMUERZO con amigos", _categories()) == "Comida"


def test_match_con_palabra_mal_etiquetada_gramaticalmente():
    # "uber" se etiqueta como VERBO en es_core_news_sm (no como nombre
    # propio), pero el lema sigue siendo correcto — el matching no debe
    # depender de la categoría gramatical.
    assert classify("Uber a casa 80 pesos", _categories()) == "Transporte"


def test_match_por_lema_no_por_palabra_exacta():
    # "restaurante" está en la lista; "restaurantes" (plural) debe
    # matchear igual gracias a la lematización.
    assert classify("Cena en restaurantes elegantes", _categories()) == "Comida"


def test_sin_match_regresa_none():
    assert classify("Compré medicinas en la farmacia", _categories()) is None


def test_mensaje_solo_numeros_regresa_none():
    assert classify("150", _categories()) is None


def test_aprender_crea_categoria_nueva():
    categories = _categories()
    learn(categories, "Fue en el veterinario", "Salud")
    assert "Salud" in categories
    assert "veterinario" in categories["Salud"]


def test_aprender_en_categoria_existente_no_duplica():
    categories = _categories()
    learn(categories, "Otro restaurante nuevo", "Comida")
    # "restaurante" ya estaba, no debe duplicarse.
    assert categories["Comida"].count("restaurante") == 1


def test_aprender_excluye_verbos_genericos():
    categories = _categories()
    learn(categories, "Gasté mucho dinero comprando cosas", "Otros")
    # No debe incluir "gastar" (verbo) ni "mucho" (adjetivo/determinante),
    # solo sustantivos: "dinero", "cosa".
    assert "gastar" not in categories["Otros"]
    assert "gasté" not in categories["Otros"]
    assert "dinero" in categories["Otros"]


def test_clasificar_despues_de_aprender():
    categories = _categories()
    learn(categories, "Fue en el veterinario", "Salud")
    assert classify("Otra vez veterinario 200", categories) == "Salud"


def test_categorias_vacias_no_truena():
    assert classify("Cualquier mensaje", {}) is None
