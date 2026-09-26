"""
Pruebas de integración de la Fase C4: /corregir (categoría y método de
pago, con ajuste del aprendizaje) y el reintento automático de un gasto
que falló por token inválido, en cuanto el usuario reautoriza.

Mismo enfoque que los archivos de prueba anteriores: moto para DynamoDB
real, mocks solo para las llamadas de red externas.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_correction_and_retry.py -v
"""

import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-c4")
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


@pytest.fixture
def sheet_state():
    """Simula el contenido real del Sheet (encabezado + filas), para que get_last_row/update_row tengan algo con qué trabajar."""
    return {
        "rows": [["Fecha", "Monto", "Categoría", "Descripción", "Método de pago"]],
    }


@pytest.fixture(autouse=True)
def mocked_externals(dynamo_table, sent_messages, written_rows, sheet_state):
    with patch("handler.send_message") as mock_send, \
         patch("handler.append_expense_row") as mock_append, \
         patch("handler.ensure_payment_method_column") as mock_migrate, \
         patch("handler.get_last_row") as mock_get_last_row, \
         patch("handler.update_row") as mock_update_row, \
         patch("handler.google_oauth.refresh_access_token") as mock_refresh, \
         patch("handler.google_oauth.exchange_code") as mock_exchange:

        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent_messages.append(text)

        def _append(token, sheet_id, row):
            written_rows.append(row)
            sheet_state["rows"].append(row)
        mock_append.side_effect = _append

        mock_migrate.return_value = None

        def _get_last_row(token, sheet_id):
            rows = sheet_state["rows"]
            if len(rows) <= 1:
                return None
            return len(rows), rows[-1]
        mock_get_last_row.side_effect = _get_last_row

        def _update_row(token, sheet_id, row_number, row_values):
            sheet_state["rows"][row_number - 1] = row_values
        mock_update_row.side_effect = _update_row

        mock_refresh.return_value = {"access_token": "fake-access-token"}
        mock_exchange.return_value = {"access_token": "fake-access-token", "refresh_token": "fake-refresh-token"}

        yield {"refresh": mock_refresh, "exchange": mock_exchange}


def _setup_user(chat_id="123", categories=None, default_payment_method="Efectivo"):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Salud": [], "Otros": []},
    )
    if default_payment_method:
        handler.save_default_payment_method(chat_id, default_payment_method)


# --- /corregir categoria ---

def test_corregir_categoria_actualiza_el_sheet_y_el_aprendizaje(sent_messages, sheet_state):
    import handler
    _setup_user()

    # "Veterinario..." no matchea ninguna categoría -> pregunta, se responde "Otros".
    handler.handle_expense_message("123", "Veterinario para mi mascota $300")
    handler.handle_expense_message("123", "Otros")  # responde la pregunta pendiente
    sent_messages.clear()

    assert sheet_state["rows"][-1][2] == "Otros"  # confirma que sí quedó registrado en Otros

    handler.handle_corregir("123", "/corregir categoria Salud")

    assert any("Corregido" in m and "Salud" in m for m in sent_messages)
    assert sheet_state["rows"][-1][2] == "Salud"

    user = handler.get_user("123")
    assert "veterinario" in user["categories"]["Salud"]
    # La palabra ya no debería seguir asociada a "Otros" (se restó al corregir).
    assert "veterinario" not in user["categories"].get("Otros", [])


def test_corregir_categoria_sin_gastos_avisa(sent_messages):
    import handler
    _setup_user()

    handler.handle_corregir("123", "/corregir categoria Salud")

    assert any("no hay" in m.lower() for m in sent_messages)


def test_corregir_categoria_nueva_la_crea(sent_messages, sheet_state, written_rows):
    import handler
    _setup_user()

    handler.handle_expense_message("123", "Almuerzo $15")  # match directo, se registra
    sent_messages.clear()

    handler.handle_corregir("123", "/corregir categoria Mascotas")

    assert sheet_state["rows"][-1][2] == "Mascotas"
    user = handler.get_user("123")
    assert "Mascotas" in user["categories"]


# --- /corregir pago ---

def test_corregir_pago_actualiza_el_sheet(sent_messages, sheet_state):
    import handler
    _setup_user(default_payment_method="Efectivo")

    handler.handle_expense_message("123", "Almuerzo $15")  # se registra con Efectivo
    assert sheet_state["rows"][-1][4] == "Efectivo"
    sent_messages.clear()

    handler.handle_corregir("123", "/corregir pago tarjeta")

    assert any("Corregido" in m and "Tarjeta" in m for m in sent_messages)
    assert sheet_state["rows"][-1][4] == "Tarjeta"
    # No debe haber tocado el default general del usuario.
    user = handler.get_user("123")
    assert user.get("default_payment_method") == "Efectivo"


def test_corregir_pago_valor_invalido_rechaza(sent_messages, sheet_state):
    import handler
    _setup_user()
    handler.handle_expense_message("123", "Almuerzo $15")
    sent_messages.clear()

    handler.handle_corregir("123", "/corregir pago cheque")

    assert any("uso" in m.lower() for m in sent_messages)
    assert sheet_state["rows"][-1][4] != "cheque"


def test_corregir_subcomando_desconocido(sent_messages):
    import handler
    _setup_user()
    handler.handle_expense_message("123", "Almuerzo $15")
    sent_messages.clear()

    handler.handle_corregir("123", "/corregir monto 20")

    assert any("uso" in m.lower() for m in sent_messages)


# --- Reintento automático tras /reautorizar ---

def test_token_invalido_guarda_pendiente_en_vez_de_perder_el_gasto(sent_messages, written_rows, mocked_externals):
    import handler
    _setup_user()
    mocked_externals["refresh"].side_effect = Exception("invalid_grant: token revocado")

    handler.handle_expense_message("123", "Almuerzo $15")

    assert len(written_rows) == 0  # no se escribió nada
    assert any("reautorizar" in m.lower() and "guardé" in m.lower() for m in sent_messages)

    user = handler.get_user("123")
    retries = user.get("pending_retries")
    assert retries is not None
    assert len(retries) == 1
    assert float(retries[0]["amount"]) == 15.0
    assert retries[0]["category"] == "Comida"


def test_reautorizar_reintenta_automaticamente_el_pendiente(sent_messages, written_rows, mocked_externals):
    import handler
    _setup_user()

    # 1. Falla un gasto por token inválido -> queda pendiente.
    mocked_externals["refresh"].side_effect = Exception("invalid_grant")
    handler.handle_expense_message("123", "Almuerzo $15")
    assert len(written_rows) == 0
    sent_messages.clear()

    # 2. El usuario reautoriza -> el callback de OAuth debe reintentar solo.
    mocked_externals["exchange"].side_effect = None
    mocked_externals["exchange"].return_value = {
        "access_token": "nuevo-access-token",
        "refresh_token": "nuevo-refresh-token",
    }

    event = {"queryStringParameters": {"code": "fake-code", "state": "123"}}
    response = handler.handle_oauth_callback(event)

    assert response["statusCode"] == 200
    assert len(written_rows) == 1  # ¡se registró solo, sin que el usuario reescribiera nada!
    assert written_rows[0][1] == 15.0
    assert written_rows[0][2] == "Comida"
    assert any("también registré" in m.lower() for m in sent_messages)

    user = handler.get_user("123")
    assert user.get("pending_retries") is None  # ya se limpió


def test_reautorizar_sin_pendientes_no_manda_mensaje_extra(sent_messages, written_rows, mocked_externals):
    import handler
    _setup_user()  # sin ningún gasto pendiente de reintento

    event = {"queryStringParameters": {"code": "fake-code", "state": "123"}}
    handler.handle_oauth_callback(event)

    assert len(written_rows) == 0
    assert not any("también registré" in m.lower() for m in sent_messages)
    assert any("volví a conectar" in m.lower() for m in sent_messages)
