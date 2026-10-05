"""
Pruebas de la Fase 2 de botones: el menú principal.

Verifica que:
- /ayuda y el /start de un usuario ya conectado adjuntan el teclado del
  menú principal.
- Los botones ya "listos" (Deshacer, Reautorizar, Ayuda) llaman a la misma
  lógica que su comando de texto equivalente — no hay una segunda
  implementación.
- Los botones que todavía no tienen submenú propio (Resumen, Categorías,
  Pago, Corregir) responden con la instrucción de texto equivalente, sin
  fallar en silencio.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_menu_principal.py -v
"""

import sys
import os
import json
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-menu")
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
    """Lista de (chat_id, text, reply_markup) de cada llamada a send_message."""
    return []


@pytest.fixture(autouse=True)
def mocked_send(dynamo_table, sent):
    with patch("handler.send_message") as mock_send, \
         patch("handler.answer_callback_query"):
        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent.append(
            (chat_id, text, reply_markup)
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


def _callback_event(data, chat_id="123", callback_id="cb-1"):
    body = {
        "callback_query": {
            "id": callback_id,
            "data": data,
            "message": {"message_id": 55, "chat": {"id": chat_id}},
        }
    }
    return {
        "headers": {},
        "body": json.dumps(body),
        "requestContext": {"http": {"method": "POST"}},
    }


def test_ayuda_incluye_el_menu_principal(sent):
    import handler
    handler.handle_telegram_webhook({
        "headers": {},
        "body": json.dumps({"message": {"chat": {"id": "123"}, "text": "/ayuda"}}),
        "requestContext": {"http": {"method": "POST"}},
    })

    assert len(sent) == 1
    _, text, reply_markup = sent[0]
    assert "comandos disponibles" in text.lower()
    assert reply_markup is not None
    assert "inline_keyboard" in reply_markup


def test_start_de_usuario_existente_incluye_el_menu(sent):
    import handler
    _setup_user()

    handler.handle_start("123")

    assert len(sent) == 1
    _, _, reply_markup = sent[0]
    assert reply_markup is not None


def test_boton_deshacer_llama_la_misma_logica_que_el_comando(sent):
    """menu:deshacer debe producir el mismo resultado que /deshacer (sin gastos aún)."""
    import handler
    _setup_user()

    with patch("handler.google_oauth.refresh_access_token", return_value={"access_token": "fake"}), \
         patch("handler.delete_last_row", return_value=None):
        handler.handle_telegram_webhook(_callback_event("menu:deshacer"))

    assert len(sent) == 1
    assert "no hay ningún gasto registrado" in sent[0][1].lower()


def test_boton_reautorizar_llama_handle_reauth(sent):
    import handler

    with patch("handler.google_oauth.build_auth_url", return_value="https://accounts.google.com/fake"):
        handler.handle_telegram_webhook(_callback_event("menu:reautorizar"))

    assert len(sent) == 1
    assert "https://accounts.google.com/fake" in sent[0][1]


def test_boton_ayuda_reenvia_help_text_con_menu(sent):
    import handler
    handler.handle_telegram_webhook(_callback_event("menu:ayuda"))

    assert len(sent) == 1
    _, text, reply_markup = sent[0]
    assert "comandos disponibles" in text.lower()
    assert reply_markup is not None


@pytest.mark.parametrize("accion", ["resumen", "categorias", "pago", "corregir"])
def test_botones_pendientes_de_submenu_no_fallan_en_silencio(sent, accion):
    """Fase 3 los completa; por ahora deben responder algo útil, no nada."""
    import handler
    handler.handle_telegram_webhook(_callback_event(f"menu:{accion}"))

    assert len(sent) == 1
    assert sent[0][0] == "123"
    assert len(sent[0][1]) > 0


def test_callback_data_desconocido_no_truena(sent):
    import handler
    response = handler.handle_telegram_webhook(_callback_event("menu:algo-que-no-existe"))

    assert response["statusCode"] == 200
    assert len(sent) == 0
