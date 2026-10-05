"""
Pruebas de integración de la Fase E: comando /resumen de punta a punta.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_resumen_flow.py -v
"""

import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-resumen")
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


@pytest.fixture(autouse=True)
def mocked_externals(dynamo_table, sent_messages):
    with patch("handler.send_message") as mock_send, \
         patch("handler.get_all_rows") as mock_get_all_rows, \
         patch("handler.google_oauth.refresh_access_token") as mock_refresh:

        mock_send.side_effect = lambda chat_id, text, reply_markup=None: sent_messages.append(text)
        mock_refresh.return_value = {"access_token": "fake-access-token"}

        yield {"get_all_rows": mock_get_all_rows}


def _setup_user(chat_id="123"):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
    )


def test_resumen_sin_argumento_pide_uso(sent_messages):
    import handler
    _setup_user()

    handler.handle_resumen("123", "/resumen")

    assert any("uso" in m.lower() for m in sent_messages)


def test_resumen_argumento_invalido_pide_uso(sent_messages):
    import handler
    _setup_user()

    handler.handle_resumen("123", "/resumen trimestre")

    assert any("uso" in m.lower() for m in sent_messages)


def test_resumen_sin_gastos_avisa(sent_messages, mocked_externals):
    import handler
    _setup_user()
    mocked_externals["get_all_rows"].return_value = []

    handler.handle_resumen("123", "/resumen mes")

    assert any("no tienes gastos" in m.lower() for m in sent_messages)


def test_resumen_mes_con_gastos_reales(sent_messages, mocked_externals):
    import handler
    from extraction.dates import fecha_hoy_iso, inicio_mes_iso
    _setup_user()

    mocked_externals["get_all_rows"].return_value = [
        [fecha_hoy_iso(), 100.0, "Comida", "Almuerzo", "Efectivo"],
        [fecha_hoy_iso(), 50.0, "Transporte", "Uber", "Tarjeta"],
        ["2020-01-01", 999.0, "Comida", "Fuera de rango", "Efectivo"],  # muy viejo, fuera del mes
    ]

    handler.handle_resumen("123", "/resumen mes")

    mensaje = sent_messages[-1]
    assert "Comida" in mensaje
    assert "Transporte" in mensaje
    assert "$100.00" in mensaje
    assert "$50.00" in mensaje
    assert "Total: $150.00" in mensaje
    assert "999" not in mensaje  # el gasto viejo no debe aparecer
    assert inicio_mes_iso() in mensaje  # muestra el rango de fechas


def test_resumen_acepta_variantes_de_anio(sent_messages, mocked_externals):
    import handler
    from extraction.dates import fecha_hoy_iso
    _setup_user()
    mocked_externals["get_all_rows"].return_value = [
        [fecha_hoy_iso(), 10.0, "Comida", "Café", "Efectivo"],
    ]

    for variante in ["año", "ano", "anio"]:
        sent_messages.clear()
        handler.handle_resumen("123", f"/resumen {variante}")
        assert any("Total: $10.00" in m for m in sent_messages)


def test_resumen_incluye_desglose_por_metodo_de_pago(sent_messages, mocked_externals):
    import handler
    from extraction.dates import fecha_hoy_iso
    _setup_user()
    mocked_externals["get_all_rows"].return_value = [
        [fecha_hoy_iso(), 100.0, "Comida", "Almuerzo", "Efectivo"],
        [fecha_hoy_iso(), 200.0, "Comida", "Cena", "Tarjeta"],
    ]

    handler.handle_resumen("123", "/resumen semana")

    mensaje = sent_messages[-1]
    assert "Por método de pago" in mensaje
    assert "Efectivo: $100.00" in mensaje
    assert "Tarjeta: $200.00" in mensaje


def test_resumen_sin_usuario_pide_start(sent_messages):
    import handler
    handler.handle_resumen("999", "/resumen mes")
    assert any("/start" in m for m in sent_messages)
