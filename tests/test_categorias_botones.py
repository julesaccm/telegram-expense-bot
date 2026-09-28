"""
Pruebas de la Fase 5 de botones: gestión de categorías (/categorias).

Verifica que:
- El botón "📂 Categorías" del menú principal abre el submenú real (ya no
  el texto interino de las fases anteriores).
- "Eliminar" queda 100% resuelto por botón: lista las categorías
  existentes, tocar una la elimina de inmediato.
- "Agregar" y "Renombrar" no pueden evitar pedir un nombre por texto (la
  categoría nueva todavía no existe) — el botón solo arranca ese flujo
  (`pending_category_action`), y el siguiente mensaje de texto del
  usuario se interpreta como la respuesta, no como un gasto nuevo.
- /cancelar y "otro comando reconocido mientras hay un pendiente" también
  cancelan una acción de categorías a medias, igual que ya hacían con un
  gasto a medias.
- Un pendiente de categorías expirado no revive: el siguiente texto se
  trata como lo que sea normalmente (un gasto, en este caso).

Ejecutar con:
    PYTHONPATH=src pytest tests/test_categorias_botones.py -v
"""

import sys
import os
import json
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-categorias-botones")
os.environ.setdefault("ENCRYPTION_KEY", "sPRWNAxOJcvHrDbe9lgt45Ck1nSevAK7yYU9y5jxc-c=")

import pytest  # noqa: E402
from moto import mock_aws  # noqa: E402
import boto3  # noqa: E402


@pytest.fixture
def dynamo_table():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-east-1")
        ddb.create_table(
            TableName=os.environ["DYNAMODB_TABLE_NAME"],
            KeySchema=[{"AttributeName": "chat_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "chat_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield ddb


@pytest.fixture
def sent():
    return []  # (chat_id, text, reply_markup)


@pytest.fixture
def edited():
    return []  # (chat_id, message_id, text, reply_markup)


@pytest.fixture(autouse=True)
def mocked_send(dynamo_table, sent, edited):
    with patch("handler.send_message") as mock_send, \
         patch("handler.edit_message_text") as mock_edit, \
         patch("handler.answer_callback_query"):
        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent.append((chat_id, text, reply_markup))
        mock_edit.side_effect = lambda chat_id, message_id, text, reply_markup=None: edited.append(
            (chat_id, message_id, text, reply_markup)
        )
        yield


def _setup_user(chat_id="123", categories=None):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Salud": [], "Otros": []},
    )
    return chat_id


def _message_event(text, chat_id="123"):
    return {
        "headers": {},
        "body": json.dumps({"message": {"chat": {"id": chat_id}, "text": text}}),
        "requestContext": {"http": {"method": "POST"}},
    }


def _callback_event(data, chat_id="123", message_id=99, callback_id="cb-1"):
    body = {
        "callback_query": {
            "id": callback_id,
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": chat_id}},
        }
    }
    return {
        "headers": {},
        "body": json.dumps(body),
        "requestContext": {"http": {"method": "POST"}},
    }


# --------------------------------------------------------------- Submenú --

def test_menu_categorias_edita_con_el_submenu_real(sent, edited):
    """Ya no debe mandar el texto interino de las Fases 2-4."""
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("menu:categorias"))

    assert len(sent) == 0
    assert len(edited) == 1
    texto, reply_markup = edited[0][2], edited[0][3]
    assert "tus categorías" in texto.lower()
    botones = {b["callback_data"] for row in reply_markup["inline_keyboard"] for b in row}
    assert {"categorias:agregar", "categorias:eliminar", "categorias:renombrar", "menu:volver"} <= botones


# ------------------------------------------------------------- Eliminar --

def test_categorias_eliminar_lista_las_existentes(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:eliminar"))

    assert len(edited) == 1
    botones = [b["callback_data"] for row in edited[0][3]["inline_keyboard"] for b in row]
    assert "categorias:eliminar:idx:0" in botones
    assert "menu:volver" in botones


def test_categorias_eliminar_por_indice_borra_y_regresa_al_menu(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:eliminar:idx:0"))  # "Comida"

    assert any("eliminada" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert "Comida" not in user["categories"]
    assert len(edited) == 1  # la vuelta al menú principal


def test_categorias_eliminar_ultima_categoria_no_se_permite(sent, edited):
    import handler
    _setup_user(categories={"Única": []})

    handler.handle_telegram_webhook(_callback_event("categorias:eliminar:idx:0"))

    assert any("única categoría restante" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert "Única" in user["categories"]  # no se tocó


def test_categorias_eliminar_indice_invalido_no_revienta(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:eliminar:idx:99"))

    assert any("ya no existe" in t.lower() for _, t, _ in sent)


# -------------------------------------------------------------- Agregar --

def test_categorias_agregar_arranca_el_flujo_de_texto(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))

    assert any("escribe el nombre" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert user["pending_category_action"]["type"] == "agregar"
    assert len(edited) == 1  # vuelta al menú principal


def test_texto_tras_agregar_crea_la_categoria(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))
    handler.handle_telegram_webhook(_message_event("Mascotas"))

    assert any("'mascotas' agregada" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert "Mascotas" in user["categories"]
    assert not user.get("pending_category_action")


def test_texto_tras_agregar_con_nombre_repetido_avisa_y_no_duplica(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))
    handler.handle_telegram_webhook(_message_event("Comida"))  # ya existe

    assert any("ya tienes una categoría" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert list(user["categories"].keys()).count("Comida") == 1
    assert not user.get("pending_category_action")


# ------------------------------------------------------------ Renombrar --

def test_categorias_renombrar_lista_las_existentes(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:renombrar"))

    assert len(edited) == 1
    botones = [b["callback_data"] for row in edited[0][3]["inline_keyboard"] for b in row]
    assert "categorias:renombrar:idx:0" in botones


def test_categorias_renombrar_por_indice_arranca_el_flujo_y_texto_lo_completa(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:renombrar:idx:0"))  # "Comida"
    assert any("escribe el nuevo nombre para 'comida'" in t.lower() for _, t, _ in sent)

    handler.handle_telegram_webhook(_message_event("Restaurantes"))

    assert any("'comida' ahora se llama 'restaurantes'" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert "Restaurantes" in user["categories"]
    assert "Comida" not in user["categories"]
    assert not user.get("pending_category_action")


# ---------------------------------------------------------- Cancelación --

def test_cancelar_descarta_la_accion_de_categorias_sin_cambiar_nada(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))
    handler.handle_telegram_webhook(_message_event("/cancelar"))

    assert any("no se hizo ningún cambio" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert not user.get("pending_category_action")
    assert set(user["categories"].keys()) == {"Comida", "Salud", "Otros"}


def test_otro_comando_reconocido_cancela_la_accion_de_categorias(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))
    handler.handle_telegram_webhook(_message_event("/ayuda"))

    assert any("cancelé la edición de categorías" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert not user.get("pending_category_action")


def test_pendiente_expirado_no_revive_se_trata_como_texto_normal(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("categorias:agregar"))
    vencido = (datetime.now(timezone.utc) - timedelta(minutes=999)).isoformat()
    handler.save_pending_category_action("123", "agregar", vencido)

    resuelto = handler._try_resolve_pending_category_action("123", "Mascotas")

    assert resuelto is False
    user = handler.get_user("123")
    assert not user.get("pending_category_action")
    assert "Mascotas" not in user["categories"]
