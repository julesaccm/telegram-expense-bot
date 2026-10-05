"""
Pruebas de la Fase 3 de botones: submenús de Resumen, Pago y Corregir.

Verifica que:
- Los botones de primer nivel (menu:resumen, menu:pago, menu:corregir)
  editan el mismo mensaje para mostrar su submenú, en vez de mandar uno
  nuevo — así no se llena el chat.
- Las hojas del árbol (resumen:semana, pago:efectivo, corregir:pago:tarjeta,
  corregir:categoria:idx:N) ejecutan la MISMA lógica que ya usan los
  comandos de texto (/resumen, /pago, /corregir), y después regresan al
  menú principal editando el mensaje.
- corregir:categoria:otra no inventa nada: le dice al usuario el comando
  de texto para una categoría que todavía no existe.
- Un usuario no conectado no puede completar ninguna de estas acciones por
  botón, igual que no puede por texto.

Nota: learn/unlearn (extraction.classifier) requieren un modelo de spaCy
que no está instalado en este entorno de pruebas (ver test_classifier.py,
test_correction_and_retry.py) — no relacionado con esta fase, por eso se
mockean aquí igual que se haría en /corregir por texto.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_submenus_fase3.py -v
"""

import sys
import os
import json
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-submenus")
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
    return []  # (chat_id, text, reply_markup) de cada send_message


@pytest.fixture
def edited():
    return []  # (chat_id, message_id, text, reply_markup) de cada edit_message_text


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


def _setup_user(chat_id="123"):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
    )
    return chat_id


def _set_default_payment_method(chat_id, method):
    import handler
    handler.save_default_payment_method(str(chat_id), method)


def _callback_event(data, chat_id="123", message_id=55, callback_id="cb-1"):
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


# ---------------------------------------------------------------- Resumen --

def test_menu_resumen_edita_el_mensaje_con_el_submenu(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("menu:resumen"))

    assert len(sent) == 0
    assert len(edited) == 1
    _, message_id, texto, reply_markup = edited[0]
    assert message_id == 55
    assert "periodo" in texto.lower()
    botones = {b["callback_data"] for row in reply_markup["inline_keyboard"] for b in row}
    assert {"resumen:semana", "resumen:mes", "resumen:anio", "menu:volver"} <= botones


def test_resumen_semana_ejecuta_y_regresa_al_menu(sent, edited):
    import handler
    _setup_user()

    with patch("handler.google_oauth.refresh_access_token", return_value={"access_token": "fake"}), \
         patch("handler.get_all_rows", return_value=[]):
        handler.handle_telegram_webhook(_callback_event("resumen:semana"))

    assert any("no tienes gastos" in t.lower() for _, t, _ in sent)
    assert len(edited) == 1
    assert edited[0][2] == handler._MENU_PRINCIPAL_TEXTO


def test_resumen_sin_usuario_pide_start(sent, edited):
    import handler
    handler.handle_telegram_webhook(_callback_event("resumen:mes"))

    assert len(edited) == 0
    assert any("autoriza tu cuenta" in t.lower() for _, t, _ in sent)


# ------------------------------------------------------------------- Pago --

def test_menu_pago_muestra_el_default_actual(sent, edited):
    import handler
    _setup_user()
    _set_default_payment_method("123", "Efectivo")

    handler.handle_telegram_webhook(_callback_event("menu:pago"))

    assert len(edited) == 1
    assert "efectivo" in edited[0][2].lower()


def test_pago_tarjeta_actualiza_el_default_y_regresa_al_menu(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("pago:tarjeta"))

    user = handler.get_user("123")
    assert user["default_payment_method"] == "Tarjeta"
    assert any("tarjeta" in t.lower() for _, t, _ in sent)
    assert len(edited) == 1


def test_pago_sin_usuario_pide_start(sent, edited):
    import handler
    handler.handle_telegram_webhook(_callback_event("pago:efectivo"))

    assert len(edited) == 0
    assert any("autoriza tu cuenta" in t.lower() for _, t, _ in sent)


# --------------------------------------------------------------- Corregir --

def test_menu_corregir_edita_con_el_submenu(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("menu:corregir"))

    assert len(edited) == 1
    botones = {b["callback_data"] for row in edited[0][3]["inline_keyboard"] for b in row}
    assert {"corregir:categoria", "corregir:pago", "menu:volver"} <= botones


def test_corregir_pago_submenu_luego_hoja(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("corregir:pago"))
    assert len(edited) == 1
    botones = {b["callback_data"] for row in edited[0][3]["inline_keyboard"] for b in row}
    assert {"corregir:pago:efectivo", "corregir:pago:tarjeta"} <= botones

    with patch("handler.google_oauth.refresh_access_token", return_value={"access_token": "fake"}), \
         patch("handler.get_last_row", return_value=(2, ["2026-09-25", 100, "Comida", "Tacos", "Efectivo"])), \
         patch("handler.update_row") as mock_update:
        handler.handle_telegram_webhook(_callback_event("corregir:pago:tarjeta"))

    mock_update.assert_called_once()
    assert any("ahora es tarjeta" in t.lower() for _, t, _ in sent)
    assert len(edited) == 2  # submenú + vuelta al menú principal


def test_corregir_categoria_lista_categorias_existentes(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("corregir:categoria"))

    assert len(edited) == 1
    botones = [b["callback_data"] for row in edited[0][3]["inline_keyboard"] for b in row]
    assert any(b.startswith("corregir:categoria:idx:") for b in botones)
    assert "corregir:categoria:otra" in botones


def test_corregir_categoria_por_indice_corrige_y_regresa(sent, edited):
    import handler
    _setup_user()

    with patch("handler.google_oauth.refresh_access_token", return_value={"access_token": "fake"}), \
         patch("handler.get_last_row", return_value=(2, ["2026-09-25", 100, "Otros", "Tacos", "Efectivo"])), \
         patch("handler.update_row") as mock_update, \
         patch("handler.learn"), patch("handler.unlearn"):
        handler.handle_telegram_webhook(_callback_event("corregir:categoria:idx:0"))

    mock_update.assert_called_once()
    assert any("corregido" in t.lower() for _, t, _ in sent)
    assert len(edited) == 1  # solo la vuelta al menú (no hubo submenú antes en este test)


def test_corregir_categoria_otra_pide_texto_libre(sent, edited):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("corregir:categoria:otra"))

    assert any("/corregir categoria" in t for _, t, _ in sent)
    assert len(edited) == 1


def test_corregir_sin_usuario_pide_start(sent, edited):
    import handler
    handler.handle_telegram_webhook(_callback_event("corregir:pago"))

    assert len(edited) == 0
    assert any("autoriza tu cuenta" in t.lower() for _, t, _ in sent)
