"""Envío de mensajes vía la API de Telegram."""

import json
import os
import urllib.request

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_API_BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"


def _post(method: str, payload: dict):
    """POST genérico a la API de Telegram. Regresa el status HTTP, o None si falló."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{TELEGRAM_API_BASE}/{method}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status
    except Exception as exc:  # noqa: BLE001
        print(f"Error llamando a {method} de Telegram: {exc}")
        return None


def send_message(chat_id, text: str, reply_markup: dict | None = None) -> None:
    """
    Envía un mensaje de texto. `reply_markup` es opcional (Fase 1) y sirve
    para adjuntar un teclado inline construido con telegram.keyboards, ej.:
        send_message(chat_id, "Elige una opción:", reply_markup=build_main_menu())
    Si se omite, el comportamiento es idéntico al de antes de la Fase 1.
    """
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return _post("sendMessage", payload)


def edit_message_text(chat_id, message_id, text: str, reply_markup: dict | None = None) -> None:
    """
    Edita el texto (y opcionalmente el teclado) de un mensaje ya enviado.
    Se usa para navegar entre menús sin llenar el chat de mensajes nuevos.
    """
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return _post("editMessageText", payload)


def edit_message_reply_markup(chat_id, message_id, reply_markup: dict | None) -> None:
    """Cambia solo el teclado de un mensaje ya enviado, sin tocar su texto."""
    payload = {"chat_id": chat_id, "message_id": message_id}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return _post("editMessageReplyMarkup", payload)


def answer_callback_query(callback_query_id, text: str | None = None, show_alert: bool = False) -> None:
    """
    Responde a un callback_query (tap de un botón inline). Es obligatorio
    llamarlo siempre que llega uno, aunque sea sin texto: si no se llama,
    Telegram deja el botón mostrando el reloj de "cargando" en el cliente
    del usuario hasta que expira solo.
    """
    payload = {"callback_query_id": callback_query_id}
    if text:
        payload["text"] = text
    if show_alert:
        payload["show_alert"] = True
    return _post("answerCallbackQuery", payload)
