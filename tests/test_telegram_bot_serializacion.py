"""
Prueba de regresión para un bug real encontrado en producción: el
teclado de "¿qué categoría?" / "¿efectivo o tarjeta?" no se quitaba al
responder, aunque `handler._quitar_teclado_de_pregunta` sí se llamaba.

Causa raíz: DynamoDB regresa cualquier número como `Decimal`, no `int`.
`pending["question_message_id"]`, leído de vuelta de Dynamo, llegaba como
`Decimal`, y `Decimal` no es serializable a JSON por default — el
`json.dumps` dentro de `telegram.bot._post` tronaba con un `TypeError`
*antes* de siquiera intentar la llamada de red, la excepción quedaba
atrapada en silencio por el `try/except` de `_quitar_teclado_de_pregunta`,
y el teclado nunca se quitaba.

Las pruebas de `test_botones_pendientes.py` no atraparon esto porque
mockean `handler.edit_message_reply_markup` por completo — nunca se
ejecuta el `json.dumps` real. Esta prueba, a propósito, solo mockea la
capa de red (`urllib.request.urlopen` dentro de `telegram.bot`), para que
la serialización JSON sí se ejecute de verdad.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_telegram_bot_serializacion.py -v
"""

import sys
import os
import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "fake-token-para-pruebas")

import pytest  # noqa: E402


class _RespuestaFalsa(BytesIO):
    """Simula el objeto que regresa urllib.request.urlopen (soporta 'with ... as response')."""
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _mock_urlopen_ok(req, timeout=None):
    """Devuelve {"ok": true, "result": {"message_id": 42}} para cualquier llamada, sin tocar la red."""
    body = json.dumps({"ok": True, "result": {"message_id": 42}}).encode("utf-8")
    return _RespuestaFalsa(body)


def test_quitar_teclado_con_decimal_no_truena_de_verdad():
    """
    El caso real que falló en producción: un pending_expense recién leído
    de DynamoDB, con question_message_id como Decimal (no int).
    """
    import handler

    pending = {
        "amount": Decimal("50"),
        "description": "cosa rara",
        "step": "categoria",
        "question_message_id": Decimal("777"),  # así llega de verdad desde Dynamo
    }

    with patch("urllib.request.urlopen", side_effect=_mock_urlopen_ok) as mock_urlopen:
        handler._quitar_teclado_de_pregunta("123", pending)

    assert mock_urlopen.called
    req = mock_urlopen.call_args[0][0]
    payload_enviado = json.loads(req.data.decode("utf-8"))
    assert payload_enviado["message_id"] == 777
    assert payload_enviado["reply_markup"] == {"inline_keyboard": []}


def test_send_message_regresa_el_message_id_como_int():
    from telegram.bot import send_message

    with patch("urllib.request.urlopen", side_effect=_mock_urlopen_ok):
        message_id = send_message("123", "hola")

    assert message_id == 42
    assert isinstance(message_id, int)


def test_post_con_decimal_en_el_payload_no_truena():
    """Prueba directa de telegram.bot._post: un Decimal en cualquier campo no debe romper json.dumps."""
    from telegram.bot import _post

    with patch("urllib.request.urlopen", side_effect=_mock_urlopen_ok) as mock_urlopen:
        resultado = _post("editMessageReplyMarkup", {
            "chat_id": "123",
            "message_id": Decimal("999"),
            "reply_markup": {"inline_keyboard": []},
        })

    assert resultado == {"ok": True, "result": {"message_id": 42}}
    req = mock_urlopen.call_args[0][0]
    payload_enviado = json.loads(req.data.decode("utf-8"))
    assert payload_enviado["message_id"] == 999  # y no algo como "999" (string) ni truena
