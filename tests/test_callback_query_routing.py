"""
Pruebas de la Fase 1 de botones: el webhook reconoce un update de tipo
"callback_query" (tap de un botón inline), lo enruta por separado de los
mensajes de texto normales, y siempre responde el callback (para que
Telegram no deje el botón "cargando" en el cliente del usuario).

Esta fase es solo infraestructura: todavía no hay botones enviándose a los
usuarios ni acciones reales detrás de cada callback_data.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_callback_query_routing.py -v
"""

import sys
import os
import json
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-callbacks")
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


def _callback_event(data="menu:resumen", chat_id="123", message_id=55, callback_id="cb-1"):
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


def test_callback_query_responde_el_callback(dynamo_table):
    import handler

    with patch("handler.answer_callback_query") as mock_answer:
        response = handler.handle_telegram_webhook(_callback_event())

    assert response["statusCode"] == 200
    mock_answer.assert_called_once_with("cb-1")


def test_callback_query_no_se_confunde_con_mensaje_normal(dynamo_table):
    """Un callback_query no debe entrar al flujo de handle_expense_message."""
    import handler

    with patch("handler.answer_callback_query"), \
         patch("handler.handle_expense_message") as mock_expense:
        handler.handle_telegram_webhook(_callback_event())

    mock_expense.assert_not_called()


def test_mensaje_normal_sigue_funcionando_igual(dynamo_table):
    """La Fase 1 no debe romper el enrutamiento existente de mensajes de texto."""
    import handler

    sent = []
    with patch("handler.send_message") as mock_send:
        mock_send.side_effect = lambda chat_id, text, **kwargs: sent.append(text)
        handler.handle_telegram_webhook({
            "headers": {},
            "body": json.dumps({"message": {"chat": {"id": "123"}, "text": "/ayuda"}}),
            "requestContext": {"http": {"method": "POST"}},
        })

    assert any("comandos disponibles" in t.lower() for t in sent)


def test_callback_query_con_error_avisa_y_no_revienta(dynamo_table):
    """
    Si algo truena procesando el callback (ej. answer_callback_query falla),
    el webhook igual debe regresar 200 (no reintentos duplicados de Telegram)
    y avisarle al usuario con un mensaje normal en vez de dejarlo sin
    respuesta. (Desde la Fase 2, el aviso de error usa send_message, no un
    segundo intento de answer_callback_query.)
    """
    import handler

    with patch("handler.answer_callback_query", side_effect=Exception("boom")), \
         patch("handler.send_message") as mock_send:
        response = handler.handle_telegram_webhook(_callback_event())

    assert response["statusCode"] == 200
    mock_send.assert_called_once()
