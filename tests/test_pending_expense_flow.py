"""
Prueba de integración de la Fase C2: el flujo completo de registrar un
gasto, incluyendo la pregunta única de categoría, el gasto pendiente, su
expiración, /cancelar, y que otro comando lo cancele.

Usa `moto` para simular DynamoDB de verdad (no un mock superficial) y
`unittest.mock` solo para las llamadas de red externas que sí necesitan
credenciales reales (Telegram, Google) — todo lo demás (clasificación
con spaCy, lógica de negocio) corre de verdad.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_pending_expense_flow.py -v
"""

import sys
import os
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot")
os.environ.setdefault("ENCRYPTION_KEY", "sPRWNAxOJcvHrDbe9lgt45Ck1nSevAK7yYU9y5jxc-c=")  # solo para pruebas

import pytest  # noqa: E402
from moto import mock_aws  # noqa: E402
import boto3  # noqa: E402


@pytest.fixture
def dynamo_table():
    """Crea una tabla DynamoDB simulada, igual a la real, para cada prueba."""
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
def sent_messages():
    """Captura los mensajes que el bot 'mandaría' a Telegram, sin mandarlos de verdad."""
    return []


@pytest.fixture
def written_rows():
    """Captura las filas que el bot 'escribiría' en Sheets, sin escribirlas de verdad."""
    return []


@pytest.fixture(autouse=True)
def mocked_externals(dynamo_table, sent_messages, written_rows):
    """Parchea las llamadas de red externas (Telegram, Google) para todas las pruebas de este archivo."""
    with patch("handler.send_message") as mock_send, \
         patch("handler.append_expense_row") as mock_append, \
         patch("handler.ensure_payment_method_column") as mock_migrate, \
         patch("handler.google_oauth.refresh_access_token") as mock_refresh:

        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent_messages.append(text)
        mock_append.side_effect = lambda token, sheet_id, row: written_rows.append(row)
        mock_migrate.return_value = None
        mock_refresh.return_value = {"access_token": "fake-access-token"}

        yield


def _setup_user(chat_id="123", categories=None):
    """
    Nota (Fase C3): se configura un default de método de pago para que
    estas pruebas (enfocadas en el flujo de categorías, Fase C2) no se
    detengan también en la pregunta de método de pago — eso se prueba
    por separado en test_payment_flow.py.
    """
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Otros": []},
    )
    handler.save_default_payment_method(chat_id, "Efectivo")


def test_gasto_con_categoria_conocida_se_registra_sin_preguntar(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Almuerzo $15")

    assert len(written_rows) == 1
    assert written_rows[0][1] == 15.0
    assert written_rows[0][2] == "Comida"
    assert any("Registrado" in m and "Comida" in m for m in sent_messages)
    # No debió preguntar nada.
    assert not any("categoría" in m.lower() and "Registrado" not in m for m in sent_messages)


def test_gasto_sin_categoria_conocida_pregunta_una_vez(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Veterinario para mi mascota $300")

    assert len(written_rows) == 0  # no se registró todavía
    assert any("categoría" in m.lower() for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("pending_expense") is not None
    assert float(user["pending_expense"]["amount"]) == 300.0


def test_responder_la_pregunta_registra_y_ensena(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Veterinario para mi mascota $300")
    sent_messages.clear()

    handler.handle_expense_message("123", "Salud")  # respuesta a la pregunta pendiente

    assert len(written_rows) == 1
    assert written_rows[0][2] == "Salud"
    assert any("Registrado" in m and "Salud" in m for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("pending_expense") is None  # ya se limpió
    assert "veterinario" in user["categories"]["Salud"]  # aprendió la palabra

    # Un gasto futuro parecido ya no debería preguntar.
    sent_messages.clear()
    written_rows.clear()
    handler.handle_expense_message("123", "Otra vez veterinario $250")
    assert len(written_rows) == 1
    assert written_rows[0][2] == "Salud"


def test_respuesta_con_categoria_nueva_la_crea(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Cosa rara $50")
    handler.handle_expense_message("123", "Mascotas")  # categoría que no existía

    assert len(written_rows) == 1
    assert written_rows[0][2] == "Mascotas"

    user = handler.get_user("123")
    assert "Mascotas" in user["categories"]


def test_cancelar_descarta_el_pendiente_sin_registrar(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Cosa rara $50")
    sent_messages.clear()

    handler.handle_cancelar("123")

    assert len(written_rows) == 0
    assert any("cancel" in m.lower() for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("pending_expense") is None


def test_cancelar_sin_nada_pendiente_avisa(sent_messages):
    import handler
    _setup_user()

    handler.handle_cancelar("123")

    assert any("no hay" in m.lower() for m in sent_messages)


def test_otro_comando_cancela_el_pendiente_automaticamente(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Cosa rara $50")
    sent_messages.clear()

    # /ayuda es un comando reconocido; no debería tratarse como respuesta.
    handler.handle_telegram_webhook({
        "headers": {},
        "body": '{"message": {"chat": {"id": "123"}, "text": "/ayuda"}}',
        "requestContext": {"http": {"method": "POST"}},
    })

    assert len(written_rows) == 0
    user = handler.get_user("123")
    assert user.get("pending_expense") is None
    assert any("cancelé" in m.lower() for m in sent_messages)  # aviso de cancelación
    assert any("comandos disponibles" in m.lower() for m in sent_messages)  # el /ayuda sí corrió


def test_pendiente_expirado_se_trata_como_gasto_nuevo(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Cosa rara $50")

    # Forzar que el pendiente "ya expiró" (más de 20 minutos atrás).
    stale_time = (datetime.now(timezone.utc) - timedelta(minutes=25)).isoformat()
    from storage.dynamo_client import _get_table
    _get_table().update_item(
        Key={"chat_id": "123"},
        UpdateExpression="SET pending_expense.created_at = :t",
        ExpressionAttributeValues={":t": stale_time},
    )

    sent_messages.clear()
    written_rows.clear()

    # Nuevo mensaje: como el pendiente expiró, esto debe tratarse como un
    # gasto nuevo (con su propio monto), no como respuesta a la pregunta vieja.
    handler.handle_expense_message("123", "Almuerzo $20")

    assert len(written_rows) == 1
    assert written_rows[0][1] == 20.0
    assert written_rows[0][2] == "Comida"
