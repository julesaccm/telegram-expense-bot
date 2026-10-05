"""
Pruebas de integración de la Fase D: /ayer, /fecha, y que la fecha
correcta (no la de hoy) se preserve incluso cuando el registro necesita
pasar por una o dos preguntas pendientes (categoría y/o método de pago).

También cubre el caso de reintento tras /reautorizar (Fase C4): el
gasto debe reintentarse con su fecha original, no con la fecha del día
en que se reautoriza.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_dates_flow.py -v
"""

import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-dates")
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
         patch("handler.google_oauth.refresh_access_token") as mock_refresh, \
         patch("handler.google_oauth.exchange_code") as mock_exchange:

        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent_messages.append(text)
        mock_append.side_effect = lambda token, sheet_id, row: written_rows.append(row)
        mock_migrate.return_value = None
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
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Otros": []},
    )
    if default_payment_method:
        handler.save_default_payment_method(chat_id, default_payment_method)


def test_ayer_registra_con_fecha_de_ayer(written_rows):
    import handler
    from extraction.dates import fecha_ayer_iso
    _setup_user()

    handler.handle_ayer("123", "/ayer Almuerzo $15")

    assert len(written_rows) == 1
    assert written_rows[0][0] == fecha_ayer_iso()
    assert written_rows[0][1] == 15.0


def test_ayer_sin_argumento_pide_uso(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_ayer("123", "/ayer")

    assert len(written_rows) == 0
    assert any("uso" in m.lower() for m in sent_messages)


def test_fecha_especifica_registra_con_esa_fecha(written_rows):
    import handler
    _setup_user(categories={"Comida": ["almuerzo"], "Transporte": ["uber"], "Otros": []})

    handler.handle_fecha("123", "/fecha 03/09/2026 Uber 80 tarjeta")

    assert len(written_rows) == 1
    assert written_rows[0][0] == "2026-09-03"
    assert written_rows[0][4] == "Tarjeta"


def test_fecha_formato_invalido_rechaza(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_fecha("123", "/fecha no-es-fecha Uber $80")

    assert len(written_rows) == 0
    assert any("formato" in m.lower() for m in sent_messages)


def test_fecha_futura_rechaza(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_fecha("123", "/fecha 01/01/2099 Uber $80")

    assert len(written_rows) == 0
    assert any("futura" in m.lower() for m in sent_messages)


def test_fecha_sin_gasto_pide_uso(sent_messages, written_rows):
    import handler
    _setup_user()

    handler.handle_fecha("123", "/fecha 03/09/2026")

    assert len(written_rows) == 0
    assert any("uso" in m.lower() for m in sent_messages)


def test_ayer_con_categoria_desconocida_conserva_la_fecha_tras_preguntar(written_rows):
    """La fecha de /ayer no debe perderse aunque haga falta preguntar la categoría."""
    import handler
    from extraction.dates import fecha_ayer_iso
    _setup_user()

    handler.handle_ayer("123", "/ayer Veterinario para mi mascota $300")
    assert len(written_rows) == 0  # cae en pregunta pendiente

    handler.handle_expense_message("123", "Salud")  # responde la categoría

    assert len(written_rows) == 1
    assert written_rows[0][0] == fecha_ayer_iso()  # sigue siendo ayer, no hoy
    assert written_rows[0][2] == "Salud"


def test_fecha_especifica_con_cadena_de_dos_preguntas_conserva_la_fecha(written_rows):
    """Caso más exigente: /fecha + categoría desconocida + sin default de pago -> dos preguntas, la fecha debe sobrevivir ambas."""
    import handler
    _setup_user(default_payment_method=None)  # sin default de pago

    handler.handle_fecha("123", "/fecha 01/06/2026 Veterinario para mi mascota $300")
    assert len(written_rows) == 0

    handler.handle_expense_message("123", "Salud")  # responde categoría -> ahora falta método de pago
    assert len(written_rows) == 0

    handler.handle_expense_message("123", "efectivo")  # responde método de pago

    assert len(written_rows) == 1
    assert written_rows[0][0] == "2026-06-01"  # la fecha específica sobrevivió ambas preguntas
    assert written_rows[0][2] == "Salud"
    assert written_rows[0][4] == "Efectivo"


def test_reintento_tras_reautorizar_usa_la_fecha_original_no_la_de_hoy(written_rows, sent_messages, mocked_externals):
    """El reintento (Fase C4) debe usar la fecha real del gasto (ej. de /ayer), no el día en que se reautoriza."""
    import handler
    from extraction.dates import fecha_ayer_iso
    _setup_user()

    mocked_externals["refresh"].side_effect = Exception("invalid_grant")
    handler.handle_ayer("123", "/ayer Almuerzo $15")  # falla por token, se guarda pendiente con fecha de ayer
    assert len(written_rows) == 0
    sent_messages.clear()

    mocked_externals["exchange"].side_effect = None
    event = {"queryStringParameters": {"code": "fake-code", "state": "123"}}
    handler.handle_oauth_callback(event)

    assert len(written_rows) == 1
    assert written_rows[0][0] == fecha_ayer_iso()  # no la fecha de "hoy" en que se reautorizó
