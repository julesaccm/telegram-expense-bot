"""
Punto de entrada de AWS Lambda (Function URL).

Recibe el webhook de Telegram, valida el secret token, y responde al
usuario. La extracción de datos y la escritura en Sheets se agregan
en fases posteriores.
"""

import json
import os
import urllib.request

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")

TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"


def send_message(chat_id, text):
    """Envía un mensaje de texto al usuario vía la API de Telegram."""
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        TELEGRAM_API_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status
    except Exception as exc:  # noqa: BLE001 - registramos y seguimos
        print(f"Error enviando mensaje a Telegram: {exc}")
        return None


def lambda_handler(event, context):
    # 1. Validar el secret token que Telegram manda en el header.
    headers = event.get("headers", {}) or {}
    received_secret = headers.get(
        "x-telegram-bot-api-secret-token"
    ) or headers.get("X-Telegram-Bot-Api-Secret-Token")

    if TELEGRAM_WEBHOOK_SECRET and received_secret != TELEGRAM_WEBHOOK_SECRET:
        print("Secret token inválido o ausente. Rechazando solicitud.")
        return {"statusCode": 403, "body": json.dumps({"ok": False})}

    # 2. Parsear el update de Telegram.
    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return {"statusCode": 400, "body": json.dumps({"ok": False})}

    message = body.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    text = message.get("text", "")

    if chat_id and text:
        # TODO Fase 5/6/7: OAuth, extracción de monto/categoría y escritura en Sheets
        send_message(chat_id, f"Recibido: {text}\n(Aún no proceso el gasto, solo confirmo recepción)")

    return {
        "statusCode": 200,
        "body": json.dumps({"ok": True}),
    }
