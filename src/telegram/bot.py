"""Envío de mensajes vía la API de Telegram."""

import json
import os
import urllib.request
from decimal import Decimal

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_API_BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"


def _json_default(obj):
    """
    `default=` de json.dumps: convierte tipos que Python no serializa por
    sí solo. En particular, `Decimal` — lo que regresa DynamoDB para
    cualquier número (ej. un `message_id` guardado en `pending_expense`,
    ver `handler._quitar_teclado_de_pregunta`) — se vuelve `int` cuando es
    un entero exacto (todos nuestros IDs de Telegram lo son) o `float` en
    otro caso. Sin esto, un `Decimal` en el payload tira un
    TypeError *antes* de siquiera intentar la llamada de red.
    """
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _post(method: str, payload: dict) -> dict | None:
    """POST genérico a la API de Telegram. Regresa el cuerpo de la respuesta ya parseado (dict), o None si falló."""
    data = json.dumps(payload, default=_json_default).encode("utf-8")
    req = urllib.request.Request(
        f"{TELEGRAM_API_BASE}/{method}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"Error llamando a {method} de Telegram: {exc}")
        return None


def send_message(chat_id, text: str, reply_markup: dict | None = None) -> int | None:
    """
    Envía un mensaje de texto. Regresa el `message_id` del mensaje enviado
    (o `None` si hubo un error) — útil para poder editarlo después, por
    ejemplo para quitarle el teclado inline una vez que el usuario ya
    respondió (ver `edit_message_reply_markup` /
    `telegram.keyboards.remove_keyboard` y
    `handler._quitar_teclado_de_pregunta`).

    `reply_markup` es opcional y sirve para adjuntar un teclado inline
    construido con `telegram.keyboards`; si se omite, el comportamiento
    es idéntico al de antes de la Fase F (botones inline).
    """
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    body = _post("sendMessage", payload)
    if not body or not body.get("ok"):
        return None
    return body.get("result", {}).get("message_id")


def edit_message_text(chat_id, message_id, text: str, reply_markup: dict | None = None) -> bool:
    """
    Edita el texto (y opcionalmente el teclado) de un mensaje ya enviado.
    Se usa para navegar entre menús y submenús sin llenar el chat de
    mensajes nuevos. Regresa True si Telegram confirmó el cambio.
    """
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    body = _post("editMessageText", payload)
    return bool(body and body.get("ok"))


def edit_message_reply_markup(chat_id, message_id, reply_markup: dict | None) -> bool:
    """
    Cambia solo el teclado de un mensaje ya enviado, sin tocar su texto.
    Para quitar un teclado inline por completo, pasa
    `telegram.keyboards.remove_keyboard()` (un `reply_markup` con
    `inline_keyboard` vacío) — pasar `None` aquí simplemente no incluye el
    campo en la llamada a Telegram, y no lo borra. Regresa True si
    Telegram confirmó el cambio.
    """
    payload = {"chat_id": chat_id, "message_id": message_id}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    body = _post("editMessageReplyMarkup", payload)
    return bool(body and body.get("ok"))


def answer_callback_query(callback_query_id, text: str | None = None, show_alert: bool = False) -> bool:
    """
    Responde a un `callback_query` (tap de un botón inline). Es
    obligatorio llamarlo en cuanto llega uno, aunque sea sin texto: si no
    se llama, Telegram deja el botón mostrando el reloj de "cargando" en
    el cliente del usuario hasta que expira solo. Regresa True si
    Telegram confirmó la respuesta.
    """
    payload = {"callback_query_id": callback_query_id}
    if text:
        payload["text"] = text
    if show_alert:
        payload["show_alert"] = True
    body = _post("answerCallbackQuery", payload)
    return bool(body and body.get("ok"))
