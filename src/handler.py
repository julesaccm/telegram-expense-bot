"""
Punto de entrada de AWS Lambda (Function URL).

Enruta dos tipos de solicitudes:
- POST "/"              -> webhook de Telegram
- GET  "/oauth/callback" -> callback de OAuth de Google
"""

import json
import os

from telegram.bot import send_message
from oauth import google_oauth, encryption
from sheets.sheets_client import create_expense_sheet
from storage.dynamo_client import save_user

TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")


def lambda_handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "")
    raw_path = event.get("rawPath", "/")

    if method == "GET" and raw_path.rstrip("/") == "/oauth/callback":
        return handle_oauth_callback(event)

    return handle_telegram_webhook(event)


def handle_telegram_webhook(event):
    headers = event.get("headers", {}) or {}
    received_secret = headers.get("x-telegram-bot-api-secret-token") or headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )
    if TELEGRAM_WEBHOOK_SECRET and received_secret != TELEGRAM_WEBHOOK_SECRET:
        print("Secret token inválido o ausente. Rechazando solicitud.")
        return {"statusCode": 403, "body": json.dumps({"ok": False})}

    try:
        body = json.loads(event.get("body", "{}"))
    except json.JSONDecodeError:
        return {"statusCode": 400, "body": json.dumps({"ok": False})}

    message = body.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    text = (message.get("text") or "").strip()

    if not chat_id or not text:
        return {"statusCode": 200, "body": json.dumps({"ok": True})}

    if text == "/start":
        auth_url = google_oauth.build_auth_url(str(chat_id))
        send_message(
            chat_id,
            "¡Hola! Para empezar a registrar tus gastos, autoriza el acceso "
            f"a tu Google Sheet aquí:\n{auth_url}",
        )
    else:
        # TODO Fase 6/7: extracción de monto/categoría y escritura en Sheets
        send_message(chat_id, f"Recibido: {text}\n(Aún no proceso el gasto, solo confirmo recepción)")

    return {"statusCode": 200, "body": json.dumps({"ok": True})}


def handle_oauth_callback(event):
    params = event.get("queryStringParameters") or {}
    code = params.get("code")
    chat_id = params.get("state")

    if not code or not chat_id:
        return {"statusCode": 400, "body": "Faltan parámetros en la respuesta de Google."}

    try:
        tokens = google_oauth.exchange_code(code)
        access_token = tokens["access_token"]
        refresh_token = tokens.get("refresh_token")

        if not refresh_token:
            # Puede pasar si el usuario ya había autorizado antes sin 'prompt=consent'
            send_message(
                chat_id,
                "No recibí permiso de acceso continuo. Por favor ejecuta /start de nuevo.",
            )
            return {"statusCode": 200, "body": "Falta refresh_token, revisa Telegram."}

        spreadsheet_id = create_expense_sheet(access_token)
        encrypted_refresh_token = encryption.encrypt(refresh_token)
        save_user(chat_id, encrypted_refresh_token, spreadsheet_id)

        send_message(
            chat_id,
            "¡Listo! Ya creé tu Google Sheet de gastos. A partir de ahora, "
            "mándame tus gastos en lenguaje natural (ej. 'Almuerzo $15').",
        )
        return {
            "statusCode": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "body": "<h1>Autorización completa</h1><p>Ya puedes volver a Telegram.</p>",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"Error en el callback de OAuth: {exc}")
        return {"statusCode": 500, "body": "Ocurrió un error procesando la autorización."}
