"""
Pruebas de la lógica pura del comando /categorias (parsing y búsqueda de
categorías), sin depender de DynamoDB ni Telegram.

Ejecutar con:
    PYTHONPATH=src pytest tests/ -v
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# boto3 exige una región configurada incluso solo para construir el
# cliente de DynamoDB (dynamo_client.py lo hace al importarse), aunque
# estas pruebas nunca hacen una llamada real a AWS. Se fija una región
# falsa únicamente para que la importación no truene en un entorno local
# sin credenciales configuradas.
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

from handler import _parse_categorias_command, _find_category_key  # noqa: E402


def test_parse_sin_subcomando():
    assert _parse_categorias_command("/categorias") == ("", "")


def test_parse_agregar():
    assert _parse_categorias_command("/categorias agregar Mascotas") == ("agregar", "Mascotas")


def test_parse_agregar_nombre_con_espacios():
    assert _parse_categorias_command("/categorias agregar Cuidado personal") == ("agregar", "Cuidado personal")


def test_parse_renombrar_con_coma():
    result = _parse_categorias_command("/categorias renombrar Ocio, Entretenimiento y Cultura")
    assert result == ("renombrar", "Ocio, Entretenimiento y Cultura")


def test_parse_subcomando_desconocido():
    assert _parse_categorias_command("/categorias volar") == ("volar", "")


def test_find_category_key_exacto():
    categories = {"Comida": [], "Transporte": []}
    assert _find_category_key(categories, "Comida") == "Comida"


def test_find_category_key_case_insensitive():
    categories = {"Comida": [], "Transporte": []}
    assert _find_category_key(categories, "comida") == "Comida"
    assert _find_category_key(categories, "COMIDA") == "Comida"


def test_find_category_key_con_espacios_extra():
    categories = {"Cuidado personal": []}
    assert _find_category_key(categories, "  cuidado personal  ") == "Cuidado personal"


def test_find_category_key_no_encontrada():
    categories = {"Comida": [], "Transporte": []}
    assert _find_category_key(categories, "Mascotas") is None
