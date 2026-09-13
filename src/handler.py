"""
Punto de entrada de AWS Lambda (Function URL).

Enruta dos tipos de solicitudes:
- POST "/"               -> webhook de Telegram
- GET  "/oauth/callback" -> callback de OAuth de Google
"""

import json
import os
from datetime import datetime, timezone, timedelta

from telegram.bot import send_message
from oauth import google_oauth, encryption
from sheets.sheets_client import create_expense_sheet, append_expense_row, delete_last_row, get_sheet_id
from storage.dynamo_client import (
    save_user,
    get_user,
    update_sheet_id,
    update_refresh_token,
    save_categories,
    save_pending_expense,
    clear_pending_expense,
    DEFAULT_CATEGORIES,
)
from extraction.parser import extract_expense
from extraction.classifier import classify, learn

TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")

# Cuánto tiempo se espera la respuesta a "¿qué categoría es esto?" antes de
# descartar el gasto a medias (ver docs/fases/fase-14-clasificacion-flujo.md).
PENDING_EXPENSE_TIMEOUT_MINUTES = 20

HELP_TEXT = (
    "Comandos disponibles:\n"
    "/start — conectar tu cuenta de Google (primera vez)\n"
    "/reautorizar — reconectar tu cuenta si el acceso expiró o lo revocaste\n"
    "/deshacer — borrar el último gasto registrado\n"
    "/categorias — ver o administrar tus categorías personalizadas\n"
    "/cancelar — cancelar un gasto que quedó a medias esperando categoría\n"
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
        is_other_command = (
            text in {"/start", "/reautorizar", "/deshacer", "/ayuda"}
            or text == "/categorias"
            or text.startswith("/categorias ")
        )
        if is_other_command:
            # Si mandas un comando reconocido mientras hay una pregunta de
            # categoría pendiente, se cancela esa pregunta (no se queda
            # "atorada" esperando algo que ya no vas a contestar).
            _cancel_stale_pending(chat_id)

        if text == "/start":
            handle_start(chat_id)
        elif text == "/reautorizar":
            handle_reauth(chat_id)
        elif text == "/deshacer":
            handle_undo(chat_id)
        elif text == "/ayuda":
            send_message(chat_id, HELP_TEXT)
        elif text == "/categorias" or text.startswith("/categorias "):
            handle_categorias(chat_id, text)
        elif text == "/cancelar":
            handle_cancelar(chat_id)
        else:
            handle_expense_message(chat_id, text)
    except Exception as exc:  # noqa: BLE001
        print(f"Error inesperado procesando el mensaje: {exc}")
        send_message(chat_id, "Ocurrió un error inesperado de mi lado. Intenta de nuevo en un momento.")

    return {"statusCode": 200, "body": json.dumps({"ok": True})}


def _cancel_stale_pending(chat_id):
    """Si hay un gasto a medias esperando categoría, lo descarta silenciosamente (con aviso breve)."""
    user = get_user(str(chat_id))
    if user and user.get("pending_expense"):
        clear_pending_expense(str(chat_id))
        send_message(chat_id, "(Cancelé el gasto que tenías a medias esperando categoría.)")


def handle_cancelar(chat_id):
    user = get_user(str(chat_id))
    if not user or not user.get("pending_expense"):
        send_message(chat_id, "No hay ningún gasto pendiente que cancelar.")
        return
    clear_pending_expense(str(chat_id))
    send_message(chat_id, "Cancelado. Ese gasto no se registró.")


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


def handle_categorias(chat_id, text):
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de administrar categorías, autoriza tu cuenta con /start.")
        return

    categories = _get_or_seed_categories(chat_id, user)

    subcommand, argument = _parse_categorias_command(text)

    if subcommand == "":
        _send_categories_list(chat_id, categories)

    elif subcommand == "agregar":
        if not argument:
            send_message(chat_id, "Uso: /categorias agregar <nombre>")
            return
        if _find_category_key(categories, argument):
            send_message(chat_id, f"Ya tienes una categoría llamada '{argument}'.")
            return
        categories[argument] = []
        save_categories(str(chat_id), categories)
        send_message(chat_id, f"✅ Categoría '{argument}' agregada.")

    elif subcommand == "eliminar":
        if not argument:
            send_message(chat_id, "Uso: /categorias eliminar <nombre>")
            return
        key = _find_category_key(categories, argument)
        if not key:
            send_message(chat_id, f"No encontré una categoría llamada '{argument}'.")
            return
        if len(categories) <= 1:
            send_message(chat_id, "No puedes eliminar tu única categoría restante.")
            return
        del categories[key]
        save_categories(str(chat_id), categories)
        send_message(
            chat_id,
            f"🗑️ Categoría '{key}' eliminada. Tus gastos ya registrados con "
            "esa categoría no cambian, solo deja de sugerirse a futuro.",
        )

    elif subcommand == "renombrar":
        if "," not in argument:
            send_message(chat_id, "Uso: /categorias renombrar <vieja>, <nueva>")
            return
        vieja_raw, _, nueva_raw = argument.partition(",")
        vieja = vieja_raw.strip()
        nueva = nueva_raw.strip()
        if not vieja or not nueva:
            send_message(chat_id, "Uso: /categorias renombrar <vieja>, <nueva>")
            return
        key = _find_category_key(categories, vieja)
        if not key:
            send_message(chat_id, f"No encontré una categoría llamada '{vieja}'.")
            return
        if _find_category_key(categories, nueva):
            send_message(
                chat_id,
                f"Ya existe una categoría llamada '{nueva}'. Elimina una de "
                "las dos primero si quieres combinarlas.",
            )
            return
        categories[nueva] = categories.pop(key)
        save_categories(str(chat_id), categories)
        send_message(
            chat_id,
            f"✅ '{key}' ahora se llama '{nueva}'. El historial ya registrado "
            "en tu Sheet conserva el nombre viejo.",
        )

    else:
        send_message(
            chat_id,
            "No reconocí ese subcomando de /categorias. Usa:\n"
            "/categorias — ver tus categorías\n"
            "/categorias agregar <nombre>\n"
            "/categorias eliminar <nombre>\n"
            "/categorias renombrar <vieja>, <nueva>",
        )


def _get_or_seed_categories(chat_id, user: dict) -> dict:
    """
    Regresa las categorías del usuario. Si no tenía (usuario de antes de
    la Fase B), le precarga el set default, lo guarda, y le avisa —
    compartido entre /categorias y el registro normal de gastos.
    """
    categories = user.get("categories")
    if not categories:
        categories = dict(DEFAULT_CATEGORIES)
        save_categories(str(chat_id), categories)
        send_message(
            chat_id,
            "Este bot ahora usa categorías personalizadas por usuario. Te "
            "precargué un set inicial (Comida, Transporte, Entretenimiento, "
            "Salud, Servicios, Otros) — edítalas cuando quieras con "
            "/categorias.",
        )
    return categories


def _parse_categorias_command(text: str) -> tuple[str, str]:
    """
    Separa '/categorias <subcomando> <argumento>' en sus partes.
    Regresa (subcomando_en_minusculas, argumento_sin_espacios_extra).
    Si no hay subcomando, regresa ("", "").
    """
    parts = text.split(maxsplit=2)
    if len(parts) == 1:
        return "", ""
    subcommand = parts[1].lower()
    argument = parts[2].strip() if len(parts) > 2 else ""
    return subcommand, argument


def _find_category_key(categories: dict, name: str) -> str | None:
    """Busca una categoría por nombre, sin importar mayúsculas/minúsculas. Regresa el nombre tal como está guardado, o None."""
    lowered = name.strip().lower()
    for key in categories:
        if key.lower() == lowered:
            return key
    return None


def _send_categories_list(chat_id, categories: dict):
    lines = ["📂 Tus categorías:"]
    for name, keywords in categories.items():
        if keywords:
            preview = ", ".join(keywords[:5])
            extra = f" (+{len(keywords) - 5} más)" if len(keywords) > 5 else ""
            lines.append(f"• {name}: {preview}{extra}")
        else:
            lines.append(f"• {name}: (sin palabras clave aún)")
    lines.append("")
    lines.append("Agregar: /categorias agregar <nombre>")
    lines.append("Eliminar: /categorias eliminar <nombre>")
    lines.append("Renombrar: /categorias renombrar <vieja>, <nueva>")
    send_message(chat_id, "\n".join(lines))


def handle_expense_message(chat_id, text):
    user = get_user(str(chat_id))
    if not user:
        send_message(
            chat_id,
            "Antes de registrar gastos, necesito que autorices el acceso "
            "a tu Google Sheet. Manda /start para empezar.",
        )
        return

    # 1. ¿Hay una pregunta de categoría pendiente? Si sí, este mensaje se
    # interpreta SIEMPRE como la respuesta (a menos que ya haya expirado).
    pending = user.get("pending_expense")
    if pending:
        if _pending_is_valid(pending):
            _resolve_pending_category(chat_id, user, pending, answer=text)
            return
        else:
            # Expiró sin respuesta: se descarta en silencio y este mensaje
            # se procesa como un gasto nuevo, no como una respuesta vieja.
            clear_pending_expense(str(chat_id))

    # 2. Extraer el monto (reutiliza extract_expense de la Fase 6 solo
    # para esto — la categorización ya no viene de ahí, es el classifier).
    expense = extract_expense(text)
    if not expense:
        send_message(
            chat_id,
            "No logré identificar un monto en tu mensaje 🤔\n"
            "Intenta algo como: 'Almuerzo $15' o 'Uber 80 pesos'. "
            "Manda /ayuda si quieres ver los comandos disponibles.",
        )
        return

    amount = expense["amount"]
    description = expense["description"]

    # 3. Clasificar con el diccionario de categorías del propio usuario.
    categories = _get_or_seed_categories(chat_id, user)
    category = classify(description, categories)

    if category:
        # Coincidencia encontrada: se registra de inmediato, un solo mensaje.
        _finish_registering_expense(chat_id, user, amount, category, description)
        return

    # 4. Sin coincidencia ("cae en Otros"): se pregunta una sola vez.
    save_pending_expense(str(chat_id), amount, description, datetime.now(timezone.utc).isoformat())
    existing_names = ", ".join(categories.keys()) if categories else "(ninguna todavía)"
    send_message(
        chat_id,
        f"¿Qué categoría es este gasto de ${amount:.2f}?\n"
        f"Tus categorías: {existing_names}\n"
        "Escribe el nombre de una existente, o una nueva (se crea sola). "
        "Manda /cancelar si no quieres registrar este gasto.",
    )


def _pending_is_valid(pending: dict) -> bool:
    """Verifica que el gasto pendiente no haya expirado (timeout sin respuesta)."""
    try:
        created_at = datetime.fromisoformat(pending["created_at"])
    except (KeyError, ValueError, TypeError):
        return False
    age = datetime.now(timezone.utc) - created_at
    return age <= timedelta(minutes=PENDING_EXPENSE_TIMEOUT_MINUTES)


def _resolve_pending_category(chat_id, user, pending, answer: str):
    answer = answer.strip()
    if not answer:
        send_message(chat_id, "¿Qué categoría le pongo a ese gasto? Escribe un nombre (uno nuevo está bien).")
        return

    categories = _get_or_seed_categories(chat_id, user)
    category = _find_category_key(categories, answer) or answer  # si no existe, se crea con ese nombre

    amount = float(pending["amount"])  # DynamoDB regresa Decimal, se convierte antes de usarlo
    description = pending["description"]

    learn(categories, description, category)
    save_categories(str(chat_id), categories)
    clear_pending_expense(str(chat_id))

    _finish_registering_expense(chat_id, user, amount, category, description)


def _finish_registering_expense(chat_id, user, amount, category, description):
    access_token = _get_valid_access_token(chat_id, user)
    if not access_token:
        return  # _get_valid_access_token ya le avisó al usuario qué pasó

    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    row = [fecha, amount, category, description]

    try:
        append_expense_row(access_token, user["spreadsheet_id"], row)
    except Exception as exc:  # noqa: BLE001
        print(f"Error escribiendo en Sheets: {exc}")
        send_message(chat_id, "Tuve un problema guardando tu gasto. Intenta de nuevo en un momento.")
        return

    send_message(
        chat_id,
        f"✅ Registrado: ${amount:.2f} — {category}\n({description})",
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
