"""
Punto de entrada de AWS Lambda (Function URL).

Enruta dos tipos de solicitudes:
- POST "/"               -> webhook de Telegram
- GET  "/oauth/callback" -> callback de OAuth de Google
"""

import json
import os
from datetime import datetime, timezone

from telegram.bot import send_message
from oauth import google_oauth, encryption
from sheets.sheets_client import create_expense_sheet, append_expense_row, delete_last_row, get_sheet_id
from storage.dynamo_client import save_user, get_user, update_sheet_id, update_refresh_token
from extraction.parser import extract_expense

TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")

HELP_TEXT = (
    "Comandos disponibles:\n"
    "/start — conectar tu cuenta de Google (primera vez)\n"
    "/reautorizar — reconectar tu cuenta si el acceso expiró o lo revocaste\n"
    "/deshacer — borrar el último gasto registrado\n"
    "/ayuda — ver este mensaje\n\n"
    "Para registrar un gasto, solo escríbelo en lenguaje natural, ej. "
    "'Almuerzo $15' o 'Uber 80 pesos'."
)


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

    # Red de seguridad: cualquier error no previsto aquí abajo no debe
    # regresar 500, porque Telegram reintentaría la entrega y podría
    # duplicar el registro de un gasto. Siempre respondemos 200 a Telegram;
    # el error queda en CloudWatch Logs para diagnóstico.
    try:
        if text == "/start":
            handle_start(chat_id)
        elif text == "/reautorizar":
            handle_reauth(chat_id)
        elif text == "/deshacer":
            handle_undo(chat_id)
        elif text == "/ayuda":
            send_message(chat_id, HELP_TEXT)
        else:
            handle_expense_message(chat_id, text)
    except Exception as exc:  # noqa: BLE001
        print(f"Error inesperado procesando el mensaje: {exc}")
        send_message(chat_id, "Ocurrió un error inesperado de mi lado. Intenta de nuevo en un momento.")

    return {"statusCode": 200, "body": json.dumps({"ok": True})}


def handle_start(chat_id):
    existing_user = get_user(str(chat_id))
    if existing_user:
        send_message(
            chat_id,
            "Ya tienes una cuenta conectada y tu hoja de gastos existente sigue "
            "activa — no hace falta volver a autorizar.\n"
            "Si necesitas reconectar tu acceso (por ejemplo, lo revocaste desde "
            "tu cuenta de Google), usa /reautorizar en vez de /start.",
        )
        return
    handle_reauth(chat_id)


def handle_reauth(chat_id):
    auth_url = google_oauth.build_auth_url(str(chat_id))
    send_message(
        chat_id,
        "Autoriza el acceso a tu Google Sheet aquí:\n"
        f"{auth_url}",
    )


def handle_undo(chat_id):
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Aún no tienes gastos registrados. Manda /start para empezar.")
        return

    access_token = _get_valid_access_token(chat_id, user)
    if not access_token:
        return  # _get_valid_access_token ya le avisó al usuario qué pasó

    if "sheet_id" not in user:
        # Registro creado antes de que guardáramos sheet_id: lo consultamos
        # y lo dejamos corregido para la próxima vez, sin pedir reautorización.
        try:
            sheet_id = get_sheet_id(access_token, user["spreadsheet_id"])
            update_sheet_id(str(chat_id), sheet_id)
            print(f"sheet_id autocorregido para chat_id={chat_id}: {sheet_id}")
        except Exception as exc:  # noqa: BLE001
            print(f"No se pudo autocorregir sheet_id: {exc}")
            send_message(chat_id, "No pude ubicar tu hoja de gastos. Intenta de nuevo en un momento.")
            return
    else:
        sheet_id = int(user["sheet_id"])

    try:
        deleted_row = delete_last_row(access_token, user["spreadsheet_id"], sheet_id)
    except Exception as exc:  # noqa: BLE001
        print(f"Error borrando la última fila: {exc}")
        send_message(chat_id, "Tuve un problema deshaciendo el último gasto. Intenta de nuevo en un momento.")
        return

    if not deleted_row:
        send_message(chat_id, "No hay ningún gasto registrado todavía que deshacer.")
        return

    fecha, monto, categoria, descripcion = (deleted_row + ["", "", "", ""])[:4]
    send_message(
        chat_id,
        f"🗑️ Deshecho: ${monto} — {categoria}\n({descripcion}, {fecha})",
    )


def handle_expense_message(chat_id, text):
    # 1. El usuario debe haber autorizado antes con /start.
    user = get_user(str(chat_id))
    if not user:
        send_message(
            chat_id,
            "Antes de registrar gastos, necesito que autorices el acceso "
            "a tu Google Sheet. Manda /start para empezar.",
        )
        return

    # 2. Intentar extraer monto y categoría del mensaje.
    expense = extract_expense(text)
    if not expense:
        send_message(
            chat_id,
            "No logré identificar un monto en tu mensaje 🤔\n"
            "Intenta algo como: 'Almuerzo $15' o 'Uber 80 pesos'. "
            "Manda /ayuda si quieres ver los comandos disponibles.",
        )
        return

    # 3. Refrescar el access token con el refresh token guardado (cifrado).
    access_token = _get_valid_access_token(chat_id, user)
    if not access_token:
        return  # _get_valid_access_token ya le avisó al usuario qué pasó

    # 4. Escribir el gasto en el Sheet del usuario.
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    row = [fecha, expense["amount"], expense["category"], expense["description"]]

    try:
        append_expense_row(access_token, user["spreadsheet_id"], row)
    except Exception as exc:  # noqa: BLE001
        print(f"Error escribiendo en Sheets: {exc}")
        send_message(chat_id, "Tuve un problema guardando tu gasto. Intenta de nuevo en un momento.")
        return

    send_message(
        chat_id,
        f"✅ Registrado: ${expense['amount']:.2f} — {expense['category']}\n"
        f"({expense['description']})",
    )


def _get_valid_access_token(chat_id, user: dict) -> str | None:
    """
    Descifra el refresh token y obtiene un access token vigente.
    Si el token ya no es válido (expiró o el usuario revocó el acceso desde
    su cuenta de Google), avisa al usuario y regresa None.
    """
    try:
        refresh_token = encryption.decrypt(user["refresh_token"])
        tokens = google_oauth.refresh_access_token(refresh_token)
        return tokens["access_token"]
    except Exception as exc:  # noqa: BLE001
        print(f"Error refrescando el access token (posible revocación): {exc}")
        send_message(
            chat_id,
            "Tu acceso a Google expiró o fue revocado. Manda /reautorizar para "
            "reconectar tu cuenta (tu hoja de gastos actual se conserva).",
        )
        return None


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
            send_message(
                chat_id,
                "No recibí permiso de acceso continuo. Por favor ejecuta /start o "
                "/reautorizar de nuevo.",
            )
            return {"statusCode": 200, "body": "Falta refresh_token, revisa Telegram."}

        existing_user = get_user(chat_id)
        encrypted_refresh_token = encryption.encrypt(refresh_token)

        if existing_user and existing_user.get("spreadsheet_id"):
            # Ya tenía una hoja: NO se crea una nueva (evita perder el
            # histórico). Solo se actualiza el token de acceso.
            update_refresh_token(chat_id, encrypted_refresh_token)
            confirmation_text = (
                "¡Listo! Volví a conectar tu cuenta de Google. Tu hoja de "
                "gastos existente sigue siendo la misma, no se creó ninguna "
                "nueva."
            )
        else:
            spreadsheet_id, sheet_id = create_expense_sheet(access_token)
            save_user(chat_id, encrypted_refresh_token, spreadsheet_id, sheet_id)
            confirmation_text = (
                "¡Listo! Ya creé tu Google Sheet de gastos. A partir de ahora, "
                "mándame tus gastos en lenguaje natural (ej. 'Almuerzo $15')."
            )

        send_message(chat_id, confirmation_text)
        return {
            "statusCode": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "body": "<h1>Autorización completa</h1><p>Ya puedes volver a Telegram.</p>",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"Error en el callback de OAuth: {exc}")
        return {"statusCode": 500, "body": "Ocurrió un error procesando la autorización."}
