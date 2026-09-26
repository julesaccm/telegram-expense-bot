"""
Pruebas de integración de la Fase C3: detección/default de método de
pago, la cadena de dos preguntas (categoría -> método de pago) cuando
ambas hacen falta, y la migración del encabezado del Sheet a 5 columnas.

Mismo enfoque que test_pending_expense_flow.py: moto para DynamoDB real,
mocks solo para las llamadas de red externas (Telegram, Google, Sheets).

Ejecutar con:
    PYTHONPATH=src pytest tests/test_payment_flow.py -v
"""

import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-payment")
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
def sent_messages():
    return []


@pytest.fixture
def written_rows():
    return []


@pytest.fixture(autouse=True)
def mocked_externals(dynamo_table, sent_messages, written_rows):
    with patch("handler.send_message") as mock_send, \
         patch("handler.append_expense_row") as mock_append, \
         patch("handler.ensure_payment_method_column") as mock_migrate, \
         patch("handler.google_oauth.refresh_access_token") as mock_refresh:

        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent_messages.append(text)
        mock_append.side_effect = lambda token, sheet_id, row: written_rows.append(row)
        mock_migrate.return_value = None  # no hace nada, solo confirmamos que se llamó
        mock_refresh.return_value = {"access_token": "fake-access-token"}

        yield mock_migrate


def _setup_user(chat_id="123", categories=None, default_payment_method=None):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Otros": []},
    )
    if default_payment_method:
        handler.save_default_payment_method(chat_id, default_payment_method)


def test_mencion_explicita_no_pregunta_nada(sent_messages, written_rows):
    import handler
    _setup_user()  # sin default configurado

    handler.handle_expense_message("123", "Almuerzo con tarjeta $15")

    assert len(written_rows) == 1
    assert written_rows[0] == ["".join(written_rows[0][0:1]), 15.0, "Comida", "Almuerzo con tarjeta $15", "Tarjeta"]
    assert any("Tarjeta" in m and "Registrado" in m for m in sent_messages)
    assert not any("efectivo o tarjeta" in m.lower() for m in sent_messages)


def test_sin_mencion_con_default_no_pregunta(sent_messages, written_rows):
    import handler
    _setup_user(default_payment_method="Efectivo")

    handler.handle_expense_message("123", "Almuerzo $15")

    assert len(written_rows) == 1
    assert written_rows[0][4] == "Efectivo"
    assert any("Registrado" in m and "Efectivo" in m for m in sent_messages)


def test_sin_mencion_sin_default_pregunta_y_lo_guarda(sent_messages, written_rows):
    import handler
    _setup_user()  # ni mención, ni default

    handler.handle_expense_message("123", "Almuerzo $15")

    assert len(written_rows) == 0  # no se registró todavía
    assert any("efectivo o tarjeta" in m.lower() for m in sent_messages)

    sent_messages.clear()
    handler.handle_expense_message("123", "efectivo")  # responde la pregunta

    assert len(written_rows) == 1
    assert written_rows[0][4] == "Efectivo"
    assert any("Registrado" in m for m in sent_messages)

    # El default debe haber quedado guardado para la próxima.
    user = handler.get_user("123")
    assert user.get("default_payment_method") == "Efectivo"

    # Un gasto futuro sin mención ya no debería preguntar.
    sent_messages.clear()
    written_rows.clear()
    handler.handle_expense_message("123", "Almuerzo $20")
    assert len(written_rows) == 1
    assert written_rows[0][4] == "Efectivo"
    assert not any("efectivo o tarjeta" in m.lower() for m in sent_messages)


def test_cadena_de_dos_preguntas_categoria_y_pago(sent_messages, written_rows):
    """El caso más delicado: categoría desconocida Y sin default de pago -> dos preguntas en secuencia."""
    import handler
    _setup_user()  # categorías básicas, sin default de pago

    handler.handle_expense_message("123", "Veterinario para mi mascota $300")
    assert len(written_rows) == 0
    assert any("categoría" in m.lower() for m in sent_messages)

    sent_messages.clear()
    handler.handle_expense_message("123", "Salud")  # responde la categoría
    assert len(written_rows) == 0  # todavía no, falta el método de pago
    assert any("efectivo o tarjeta" in m.lower() for m in sent_messages)

    user = handler.get_user("123")
    pending = user.get("pending_expense")
    assert pending is not None
    assert pending["step"] == "metodo_pago"
    assert pending["category"] == "Salud"

    sent_messages.clear()
    handler.handle_expense_message("123", "tarjeta")  # responde el método de pago

    assert len(written_rows) == 1
    assert written_rows[0][2] == "Salud"
    assert written_rows[0][4] == "Tarjeta"
    assert any("Registrado" in m and "Salud" in m and "Tarjeta" in m for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("pending_expense") is None
    assert user.get("default_payment_method") == "Tarjeta"
    assert "veterinario" in user["categories"]["Salud"]  # también aprendió la categoría


def test_respuesta_no_reconocida_a_pregunta_de_pago_vuelve_a_preguntar(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Almuerzo $15")  # sin default -> pregunta pago
    sent_messages.clear()

    handler.handle_expense_message("123", "no sé")  # respuesta no reconocida

    assert len(written_rows) == 0
    assert any("no reconocí" in m.lower() for m in sent_messages)

    # El pendiente debe seguir ahí (no se perdió el progreso).
    user = handler.get_user("123")
    assert user.get("pending_expense") is not None


def test_comando_pago_ver_y_configurar_default(sent_messages):
    import handler
    _setup_user()

    handler.handle_pago("123", "/pago")
    assert any("no tienes un método de pago" in m.lower() for m in sent_messages)

    sent_messages.clear()
    handler.handle_pago("123", "/pago default tarjeta")
    assert any("Tarjeta" in m for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("default_payment_method") == "Tarjeta"

    sent_messages.clear()
    handler.handle_pago("123", "/pago")
    assert any("Tarjeta" in m for m in sent_messages)


def test_migracion_del_sheet_se_llama_una_sola_vez(sent_messages, written_rows, mocked_externals):
    import handler
    mock_migrate = mocked_externals
    _setup_user(default_payment_method="Efectivo")

    handler.handle_expense_message("123", "Almuerzo $15")
    assert mock_migrate.call_count == 1

    user = handler.get_user("123")
    assert user.get("sheet_migrated") is True

    # Un segundo gasto no debe volver a llamar la migración.
    handler.handle_expense_message("123", "Almuerzo $20")
    assert mock_migrate.call_count == 1  # sigue en 1, no subió a 2
