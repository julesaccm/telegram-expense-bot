"""
Punto de entrada de AWS Lambda (Function URL).

Enruta dos tipos de solicitudes:
- POST "/"               -> webhook de Telegram
- GET  "/oauth/callback" -> callback de OAuth de Google
"""

import json
import os
from datetime import datetime, timezone, timedelta

from telegram.bot import send_message, answer_callback_query, edit_message_text, edit_message_reply_markup
from telegram.keyboards import (
    build_main_menu,
    build_resumen_menu,
    build_pago_menu,
    build_corregir_menu,
    build_corregir_pago_menu,
    build_corregir_categoria_menu,
    build_pendiente_categoria_menu,
    build_pendiente_pago_menu,
    build_categorias_menu,
    build_categorias_eliminar_menu,
    build_categorias_renombrar_menu,
    remove_keyboard,
)
from oauth import google_oauth, encryption
from sheets.sheets_client import (
    create_expense_sheet,
    append_expense_row,
    delete_last_row,
    get_sheet_id,
    ensure_payment_method_column,
    get_last_row,
    update_row,
    get_all_rows,
)
from storage.dynamo_client import (
    save_user,
    get_user,
    update_sheet_id,
    update_refresh_token,
    save_categories,
    save_pending_expense,
    clear_pending_expense,
    save_pending_category_action,
    clear_pending_category_action,
    save_default_payment_method,
    mark_sheet_migrated,
    save_pending_retry,
    save_pending_retries,
    clear_pending_retries,
    DEFAULT_CATEGORIES,
)
from extraction.parser import extract_expense
from extraction.classifier import classify, learn, unlearn
from extraction.payment import detect_payment_method, normalize_payment_answer
from extraction.dates import (
    fecha_hoy_iso,
    fecha_ayer_iso,
    parse_fecha_argumento,
    inicio_semana_iso,
    inicio_mes_iso,
    inicio_anio_iso,
)
from reports.summary import summarize

TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")

# Cuánto tiempo se espera la respuesta a una pregunta pendiente (categoría
# o método de pago) antes de descartar el gasto a medias.
PENDING_EXPENSE_TIMEOUT_MINUTES = 20

HELP_TEXT = (
    "Comandos disponibles:\n"
    "/start — conectar tu cuenta de Google (primera vez)\n"
    "/reautorizar — reconectar tu cuenta si el acceso expiró o lo revocaste\n"
    "/deshacer — borrar el último gasto registrado\n"
    "/corregir — corregir la categoría o método de pago del último gasto\n"
    "/categorias — ver o administrar tus categorías personalizadas\n"
    "/pago — ver o configurar tu método de pago por default\n"
    "/ayer <gasto> — registrar un gasto con la fecha de ayer\n"
    "/fecha DD/MM/AAAA <gasto> — registrar un gasto con una fecha específica\n"
    "/resumen semana|mes|año — ver un resumen de tus gastos por periodo\n"
    "/cancelar — cancelar un gasto que quedó a medias esperando una respuesta\n"
    "/ayuda — ver este mensaje\n\n"
    "También puedes tocar los botones de abajo 👇 en vez de escribir el "
    "comando.\n\n"
    "Para registrar un gasto, solo escríbelo en lenguaje natural, ej. "
    "'Almuerzo $15' o 'Uber 80 pesos con tarjeta'."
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

    # Un tap sobre un botón inline llega como "callback_query", no como
    # "message" (Fase 1 de botones). Se enruta aparte porque su forma es
    # distinta (trae callback_query_id, y el chat va anidado en .message).
    if "callback_query" in body:
        return handle_callback_query(body["callback_query"])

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
            or text == "/pago"
            or text.startswith("/pago ")
            or text == "/corregir"
            or text.startswith("/corregir ")
            or text == "/ayer"
            or text.startswith("/ayer ")
            or text == "/fecha"
            or text.startswith("/fecha ")
            or text == "/resumen"
            or text.startswith("/resumen ")
        )
        if is_other_command:
            # Si mandas un comando reconocido mientras hay una pregunta
            # pendiente (categoría o método de pago), se cancela esa
            # pregunta (no se queda "atorada" esperando algo que ya no
            # vas a contestar).
            _cancel_stale_pending(chat_id)

        if text == "/start":
            handle_start(chat_id)
        elif text == "/reautorizar":
            handle_reauth(chat_id)
        elif text == "/deshacer":
            handle_undo(chat_id)
        elif text == "/ayuda":
            send_message(chat_id, HELP_TEXT, reply_markup=build_main_menu())
        elif text == "/categorias" or text.startswith("/categorias "):
            handle_categorias(chat_id, text)
        elif text == "/pago" or text.startswith("/pago "):
            handle_pago(chat_id, text)
        elif text == "/corregir" or text.startswith("/corregir "):
            handle_corregir(chat_id, text)
        elif text == "/ayer" or text.startswith("/ayer "):
            handle_ayer(chat_id, text)
        elif text == "/fecha" or text.startswith("/fecha "):
            handle_fecha(chat_id, text)
        elif text == "/resumen" or text.startswith("/resumen "):
            handle_resumen(chat_id, text)
        elif text == "/cancelar":
            handle_cancelar(chat_id)
        else:
            if not _try_resolve_pending_category_action(chat_id, text):
                handle_expense_message(chat_id, text)
    except Exception as exc:  # noqa: BLE001
        print(f"Error inesperado procesando el mensaje: {exc}")
        send_message(chat_id, "Ocurrió un error inesperado de mi lado. Intenta de nuevo en un momento.")

    return {"statusCode": 200, "body": json.dumps({"ok": True})}


_MENU_PRINCIPAL_TEXTO = "Elige una opción:"


def handle_callback_query(callback_query: dict):
    """
    Punto de entrada para los taps de botones inline.

    Despacha el callback_data a la misma lógica que ya usan los comandos de
    texto — no hay una segunda implementación de /resumen, /pago, /corregir,
    etc., solo un disparador distinto. Un callback_data con más de un
    segmento (separado por ":") describe una navegación: "menu:resumen"
    abre el submenú de resumen; "resumen:semana" ya ejecuta la acción.
    """
    callback_id = callback_query.get("id")
    data = callback_query.get("data", "")
    chat_id = callback_query.get("message", {}).get("chat", {}).get("id")
    message_id = callback_query.get("message", {}).get("message_id")

    try:
        answer_callback_query(callback_id)

        if not chat_id:
            print(f"callback_query sin chat_id, se ignora: {data!r}")
            return {"statusCode": 200, "body": json.dumps({"ok": True})}

        _dispatch_callback(chat_id, message_id, data)
    except Exception as exc:  # noqa: BLE001
        print(f"Error inesperado procesando callback_query: {exc}")
        send_message(chat_id, "Ocurrió un error inesperado de mi lado. Intenta de nuevo en un momento.")

    return {"statusCode": 200, "body": json.dumps({"ok": True})}


def _dispatch_callback(chat_id, message_id, data: str):
    parts = data.split(":")
    namespace, resto = parts[0], parts[1:]

    if namespace == "menu":
        _dispatch_menu(chat_id, message_id, resto)
    elif namespace == "resumen":
        _dispatch_resumen(chat_id, message_id, resto)
    elif namespace == "pago":
        _dispatch_pago(chat_id, message_id, resto)
    elif namespace == "corregir":
        _dispatch_corregir(chat_id, message_id, resto)
    elif namespace == "pendiente":
        _dispatch_pendiente(chat_id, message_id, resto)
    elif namespace == "categorias":
        _dispatch_categorias(chat_id, message_id, resto)
    else:
        print(f"callback_data no reconocido: {data!r}")


def _dispatch_pendiente(chat_id, message_id, resto: list):
    """
    Respuesta por botón a una pregunta pendiente (Fase 4): qué categoría es
    un gasto, o si fue en efectivo o tarjeta. Reutiliza exactamente
    _resolve_pending_step, la misma función que procesa la respuesta
    cuando el usuario la escribe en vez de tocar un botón.
    """
    if not resto:
        return

    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de registrar un gasto, autoriza tu cuenta con /start.")
        return

    pending = user.get("pending_expense")
    if not pending or not _pending_is_valid(pending):
        send_message(
            chat_id,
            "Esa pregunta ya expiró o no aplica. Si tienes un gasto por registrar, mándamelo de nuevo.",
        )
        return

    tipo = resto[0]
    step_actual = pending.get("step", "categoria")

    if tipo == "categoria":
        if step_actual != "categoria":
            send_message(chat_id, "Esa pregunta ya no aplica: tu gasto avanzó a otro paso. Revisa el mensaje más reciente.")
            return

        if len(resto) > 1 and resto[1] == "otra":
            send_message(chat_id, "Escribe el nombre de la categoría directo en el chat.")
            return

        if len(resto) > 2 and resto[1] == "idx":
            categories = _get_or_seed_categories(chat_id, user)
            nombres = list(categories.keys())
            try:
                categoria = nombres[int(resto[2])]
            except (ValueError, IndexError):
                send_message(chat_id, "Esa categoría ya no existe. Escríbela directo en el chat.")
                return
            _resolve_pending_step(chat_id, user, pending, answer=categoria)
            return

        print(f"callback de pendiente categoria no reconocido: {resto!r}")
        return

    if tipo == "pago":
        if step_actual != "metodo_pago":
            send_message(chat_id, "Esa pregunta ya no aplica: tu gasto avanzó a otro paso. Revisa el mensaje más reciente.")
            return

        if len(resto) > 1 and resto[1] in {"efectivo", "tarjeta"}:
            _resolve_pending_step(chat_id, user, pending, answer=resto[1])
            return

        print(f"callback de pendiente pago no reconocido: {resto!r}")
        return

    print(f"callback de pendiente no reconocido: {resto!r}")


def _dispatch_categorias(chat_id, message_id, resto: list):
    """
    Submenú de categorías (Fase F5): categorias:eliminar(:idx:<i>) queda
    100% resuelto por botón. categorias:agregar y categorias:renombrar(:idx:<i>)
    no pueden evitar pedir un nombre nuevo por texto — solo arrancan ese
    flujo (`_iniciar_pending_category_action`) y lo confirman.
    """
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de administrar categorías, autoriza tu cuenta con /start.")
        return

    categories = _get_or_seed_categories(chat_id, user)

    if not resto:
        edit_message_text(
            chat_id, message_id, _formato_lista_categorias(categories), reply_markup=build_categorias_menu()
        )
        return

    accion = resto[0]

    if accion == "agregar":
        _iniciar_pending_category_action(chat_id, "agregar")
        send_message(chat_id, "Escribe el nombre de la categoría nueva (o manda /cancelar).")
        _volver_al_menu_principal(chat_id, message_id)
        return

    if accion == "eliminar":
        if len(resto) == 1:
            edit_message_text(
                chat_id, message_id, "¿Cuál categoría quieres eliminar?",
                reply_markup=build_categorias_eliminar_menu(list(categories.keys())),
            )
            return

        if resto[1] == "idx" and len(resto) > 2:
            nombres = list(categories.keys())
            try:
                key = nombres[int(resto[2])]
            except (ValueError, IndexError):
                send_message(chat_id, "Esa categoría ya no existe. Abre el menú de nuevo con /ayuda.")
                _volver_al_menu_principal(chat_id, message_id)
                return
            if len(categories) <= 1:
                send_message(chat_id, "No puedes eliminar tu única categoría restante.")
                _volver_al_menu_principal(chat_id, message_id)
                return
            del categories[key]
            save_categories(str(chat_id), categories)
            send_message(
                chat_id,
                f"🗑️ Categoría '{key}' eliminada. Tus gastos ya registrados con "
                "esa categoría no cambian, solo deja de sugerirse a futuro.",
            )
            _volver_al_menu_principal(chat_id, message_id)
            return

        print(f"callback de categorias eliminar no reconocido: {resto!r}")
        return

    if accion == "renombrar":
        if len(resto) == 1:
            edit_message_text(
                chat_id, message_id, "¿Cuál categoría quieres renombrar?",
                reply_markup=build_categorias_renombrar_menu(list(categories.keys())),
            )
            return

        if resto[1] == "idx" and len(resto) > 2:
            nombres = list(categories.keys())
            try:
                key = nombres[int(resto[2])]
            except (ValueError, IndexError):
                send_message(chat_id, "Esa categoría ya no existe. Abre el menú de nuevo con /ayuda.")
                _volver_al_menu_principal(chat_id, message_id)
                return
            _iniciar_pending_category_action(chat_id, "renombrar", vieja=key)
            send_message(chat_id, f"Escribe el nuevo nombre para '{key}' (o manda /cancelar).")
            _volver_al_menu_principal(chat_id, message_id)
            return

        print(f"callback de categorias renombrar no reconocido: {resto!r}")
        return

    print(f"callback de categorias no reconocido: {resto!r}")


def _volver_al_menu_principal(chat_id, message_id):
    """Redibuja el mensaje del menú (Fase 3) para que quede listo para el siguiente tap."""
    if message_id is not None:
        edit_message_text(chat_id, message_id, _MENU_PRINCIPAL_TEXTO, reply_markup=build_main_menu())
    else:
        send_message(chat_id, _MENU_PRINCIPAL_TEXTO, reply_markup=build_main_menu())


def _dispatch_menu(chat_id, message_id, resto: list):
    """Botones de primer nivel: menu:<accion>."""
    if not resto:
        return
    accion = resto[0]

    if accion == "volver":
        _volver_al_menu_principal(chat_id, message_id)
        return

    if accion == "resumen":
        if not get_user(str(chat_id)):
            send_message(chat_id, "Antes de ver un resumen, autoriza tu cuenta con /start.")
            return
        edit_message_text(
            chat_id, message_id, "¿De qué periodo quieres el resumen?", reply_markup=build_resumen_menu()
        )
        return

    if accion == "pago":
        user = get_user(str(chat_id))
        if not user:
            send_message(chat_id, "Antes de configurar el método de pago, autoriza tu cuenta con /start.")
            return
        actual = user.get("default_payment_method")
        estado = f"Tu método de pago por default es: {actual}." if actual else "No tienes un método de pago por default todavía."
        edit_message_text(chat_id, message_id, f"{estado}\n¿A cuál lo cambio?", reply_markup=build_pago_menu())
        return

    if accion == "corregir":
        if not get_user(str(chat_id)):
            send_message(chat_id, "Antes de corregir un gasto, autoriza tu cuenta con /start.")
            return
        edit_message_text(
            chat_id, message_id, "¿Qué quieres corregir del último gasto?", reply_markup=build_corregir_menu()
        )
        return

    if accion == "categorias":
        user = get_user(str(chat_id))
        if not user:
            send_message(chat_id, "Antes de administrar categorías, autoriza tu cuenta con /start.")
            return
        categories = _get_or_seed_categories(chat_id, user)
        edit_message_text(
            chat_id, message_id, _formato_lista_categorias(categories), reply_markup=build_categorias_menu()
        )
        return

    if accion in _MENU_ACCIONES_LISTAS:
        _MENU_ACCIONES_LISTAS[accion](chat_id)
        return

    print(f"acción de menú no reconocida: {accion!r}")


def _dispatch_resumen(chat_id, message_id, resto: list):
    """Hoja del submenú de resumen: resumen:<semana|mes|anio>."""
    if not resto or resto[0] not in _PERIODOS_RESUMEN:
        print(f"periodo de resumen no reconocido: {resto!r}")
        return
    if not get_user(str(chat_id)):
        send_message(chat_id, "Antes de ver un resumen, autoriza tu cuenta con /start.")
        return
    handle_resumen(chat_id, f"/resumen {resto[0]}")
    _volver_al_menu_principal(chat_id, message_id)


def _dispatch_pago(chat_id, message_id, resto: list):
    """Hoja del submenú de pago: pago:<efectivo|tarjeta>."""
    if not resto:
        return
    method = normalize_payment_answer(resto[0])
    if not method:
        print(f"método de pago no reconocido en botón: {resto!r}")
        return
    if not get_user(str(chat_id)):
        send_message(chat_id, "Antes de configurar el método de pago, autoriza tu cuenta con /start.")
        return
    save_default_payment_method(str(chat_id), method)
    send_message(chat_id, f"✅ Tu método de pago por default ahora es: {method}")
    _volver_al_menu_principal(chat_id, message_id)


def _dispatch_corregir(chat_id, message_id, resto: list):
    """
    Submenú de corregir: corregir:categoria(:idx:<i>|:otra) o corregir:pago(:efectivo|:tarjeta).
    """
    if not resto:
        return

    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de corregir un gasto, autoriza tu cuenta con /start.")
        return

    tipo = resto[0]

    if tipo == "categoria":
        if len(resto) == 1:
            categories = _get_or_seed_categories(chat_id, user)
            edit_message_text(
                chat_id, message_id, "¿Cuál es la categoría correcta?",
                reply_markup=build_corregir_categoria_menu(list(categories.keys())),
            )
            return

        if resto[1] == "otra":
            send_message(chat_id, "Escribe: /corregir categoria <nombre de la categoría nueva>")
            _volver_al_menu_principal(chat_id, message_id)
            return

        if resto[1] == "idx" and len(resto) > 2:
            categories = _get_or_seed_categories(chat_id, user)
            nombres = list(categories.keys())
            try:
                nueva_categoria = nombres[int(resto[2])]
            except (ValueError, IndexError):
                send_message(chat_id, "Esa categoría ya no existe. Abre el menú de nuevo con /ayuda.")
                _volver_al_menu_principal(chat_id, message_id)
                return
            _corregir_categoria(chat_id, user, nueva_categoria)
            _volver_al_menu_principal(chat_id, message_id)
            return

        print(f"callback de corregir categoria no reconocido: {resto!r}")
        return

    if tipo == "pago":
        if len(resto) == 1:
            edit_message_text(
                chat_id, message_id, "¿Cuál fue el método de pago correcto?",
                reply_markup=build_corregir_pago_menu(),
            )
            return

        method = normalize_payment_answer(resto[1])
        if not method:
            print(f"método de pago no reconocido en corregir: {resto!r}")
            return
        _corregir_pago(chat_id, user, method)
        _volver_al_menu_principal(chat_id, message_id)
        return

    print(f"callback de corregir no reconocido: {resto!r}")


def _cancel_stale_pending(chat_id):
    """
    Si hay un gasto o una acción de categorías a medias (Fase F5), la
    descarta silenciosamente (con aviso breve) — se llama cuando llega un
    comando reconocido distinto, para no dejar nada "atorado" esperando
    una respuesta que ya no va a llegar.
    """
    user = get_user(str(chat_id))
    if not user:
        return
    if user.get("pending_expense"):
        clear_pending_expense(str(chat_id))
        send_message(chat_id, "(Cancelé el gasto que tenías a medias esperando tu respuesta.)")
    if user.get("pending_category_action"):
        clear_pending_category_action(str(chat_id))
        send_message(chat_id, "(Cancelé la edición de categorías que tenías a medias.)")


def handle_cancelar(chat_id):
    user = get_user(str(chat_id))

    if user and user.get("pending_category_action"):
        clear_pending_category_action(str(chat_id))
        send_message(chat_id, "Cancelado. No se hizo ningún cambio a tus categorías.")
        return

    if not user or not user.get("pending_expense"):
        send_message(chat_id, "No hay ningún gasto pendiente que cancelar.")
        return
    clear_pending_expense(str(chat_id))
    send_message(chat_id, "Cancelado. Ese gasto no se registró.")


def _iniciar_pending_category_action(chat_id, tipo: str, vieja: str | None = None):
    """Arranca el flujo de texto para agregar/renombrar una categoría (Fase F5, ver build_categorias_menu)."""
    created_at = datetime.now(timezone.utc).isoformat()
    save_pending_category_action(str(chat_id), tipo, created_at, vieja=vieja)


def _try_resolve_pending_category_action(chat_id, text: str) -> bool:
    """
    Si el usuario tiene una acción de categorías a medias (arrancada por
    botón: Agregar o Renombrar, Fase F5), interpreta este mensaje de texto
    como la respuesta (el nombre nuevo) en vez de como un gasto a
    registrar. Regresa True si se consumió el mensaje así, False si no
    había nada pendiente y el mensaje debe seguir su camino normal
    (`handle_expense_message`).
    """
    user = get_user(str(chat_id))
    if not user:
        return False

    pending = user.get("pending_category_action")
    if not pending:
        return False

    if not _pending_is_valid(pending):
        clear_pending_category_action(str(chat_id))
        return False  # expiró en silencio; el mensaje se trata como uno nuevo

    tipo = pending.get("type")
    categories = _get_or_seed_categories(chat_id, user)
    nombre_nuevo = text.strip()

    if not nombre_nuevo:
        send_message(chat_id, "Ese nombre no es válido. Escribe el nombre, o manda /cancelar.")
        return True

    if tipo == "agregar":
        if _find_category_key(categories, nombre_nuevo):
            send_message(chat_id, f"Ya tienes una categoría llamada '{nombre_nuevo}'.")
            clear_pending_category_action(str(chat_id))
            return True
        categories[nombre_nuevo] = []
        save_categories(str(chat_id), categories)
        clear_pending_category_action(str(chat_id))
        send_message(chat_id, f"✅ Categoría '{nombre_nuevo}' agregada.")
        return True

    if tipo == "renombrar":
        vieja = pending.get("vieja", "")
        key = _find_category_key(categories, vieja)
        if not key:
            send_message(chat_id, f"Ya no encontré la categoría '{vieja}' (¿la eliminaste mientras tanto?).")
            clear_pending_category_action(str(chat_id))
            return True
        if _find_category_key(categories, nombre_nuevo):
            send_message(
                chat_id,
                f"Ya existe una categoría llamada '{nombre_nuevo}'. Elimina una "
                "de las dos primero si quieres combinarlas.",
            )
            clear_pending_category_action(str(chat_id))
            return True
        categories[nombre_nuevo] = categories.pop(key)
        save_categories(str(chat_id), categories)
        clear_pending_category_action(str(chat_id))
        send_message(
            chat_id,
            f"✅ '{key}' ahora se llama '{nombre_nuevo}'. El historial ya "
            "registrado en tu Sheet conserva el nombre viejo.",
        )
        return True

    # Tipo desconocido: no debería pasar, pero no nos quedamos atorados.
    print(f"pending_category_action con type desconocido: {pending!r}")
    clear_pending_category_action(str(chat_id))
    return False


def handle_pago(chat_id, text):
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de configurar el método de pago, autoriza tu cuenta con /start.")
        return

    parts = text.split(maxsplit=2)

    if len(parts) == 1:
        current = user.get("default_payment_method")
        if current:
            send_message(
                chat_id,
                f"Tu método de pago por default es: {current}.\n"
                "Para cambiarlo: /pago default efectivo (o tarjeta)",
            )
        else:
            send_message(
                chat_id,
                "No tienes un método de pago por default configurado todavía "
                "— se te preguntará la primera vez que haga falta y se "
                "guardará tu respuesta.\n"
                "También puedes configurarlo ahora: /pago default efectivo (o tarjeta)",
            )
        return

    subcommand = parts[1].lower()
    if subcommand == "default" and len(parts) > 2:
        method = normalize_payment_answer(parts[2])
        if not method:
            send_message(chat_id, "No reconocí esa opción. Usa: /pago default efectivo (o tarjeta)")
            return
        save_default_payment_method(str(chat_id), method)
        send_message(chat_id, f"✅ Tu método de pago por default ahora es: {method}")
        return

    send_message(chat_id, "Uso: /pago (ver tu default) o /pago default efectivo|tarjeta")


def handle_corregir(chat_id, text):
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de corregir un gasto, autoriza tu cuenta con /start.")
        return

    parts = text.split(maxsplit=2)
    if len(parts) < 3:
        send_message(chat_id, "Uso: /corregir categoria <nueva> o /corregir pago <efectivo|tarjeta>")
        return

    subcommand = parts[1].lower()
    argument = parts[2].strip()

    if subcommand not in {"categoria", "pago"}:
        send_message(chat_id, "Uso: /corregir categoria <nueva> o /corregir pago <efectivo|tarjeta>")
        return

    if subcommand == "categoria":
        if not argument:
            send_message(chat_id, "Uso: /corregir categoria <nueva>")
            return
        _corregir_categoria(chat_id, user, argument)
        return

    # subcommand == "pago"
    method = normalize_payment_answer(argument)
    if not method:
        send_message(chat_id, "Uso: /corregir pago efectivo (o tarjeta)")
        return
    _corregir_pago(chat_id, user, method)


def _prepare_correction(chat_id, user: dict):
    """
    Prepara lo común a cualquier corrección del último gasto: un access
    token vigente y la última fila del Sheet. Si algo falla, ya le avisó
    al usuario y regresa None (el caller simplemente corta el flujo).
    Compartido entre /corregir por texto (Fase original) y los botones de
    Corregir (Fase 3) — una sola implementación de la lectura, no dos.
    """
    access_token = _get_valid_access_token(chat_id, user)
    if not access_token:
        return None  # _get_valid_access_token ya avisó qué pasó

    try:
        last = get_last_row(access_token, user["spreadsheet_id"])
    except Exception as exc:  # noqa: BLE001
        print(f"Error leyendo la última fila para /corregir: {exc}")
        send_message(chat_id, "Tuve un problema leyendo tu Sheet. Intenta de nuevo en un momento.")
        return None

    if not last:
        send_message(chat_id, "No hay ningún gasto registrado todavía que corregir.")
        return None

    return access_token, last


def _corregir_categoria(chat_id, user: dict, nueva_categoria_input: str):
    """Corrige la categoría del último gasto. `nueva_categoria_input` puede ser una categoría existente o una nueva."""
    prepared = _prepare_correction(chat_id, user)
    if not prepared:
        return
    access_token, (row_number, row_values) = prepared
    fecha, monto, categoria_vieja, descripcion, metodo_viejo = (list(row_values) + [""] * 5)[:5]

    categories = _get_or_seed_categories(chat_id, user)
    nueva_categoria = _find_category_key(categories, nueva_categoria_input) or nueva_categoria_input

    # Ajustar el aprendizaje: restar de la categoría incorrecta, sumar a la correcta.
    if categoria_vieja:
        unlearn(categories, descripcion, categoria_vieja)
    learn(categories, descripcion, nueva_categoria)
    save_categories(str(chat_id), categories)

    nueva_fila = [fecha, monto, nueva_categoria, descripcion, metodo_viejo]
    try:
        update_row(access_token, user["spreadsheet_id"], row_number, nueva_fila)
    except Exception as exc:  # noqa: BLE001
        print(f"Error corrigiendo categoría en Sheets: {exc}")
        send_message(chat_id, "Tuve un problema corrigiendo ese gasto. Intenta de nuevo en un momento.")
        return

    vieja_str = categoria_vieja or "(sin categoría)"
    send_message(chat_id, f"✅ Corregido: {vieja_str} → {nueva_categoria}")


def _corregir_pago(chat_id, user: dict, method: str):
    """Corrige el método de pago del último gasto. `method` ya viene normalizado ('Efectivo' o 'Tarjeta')."""
    prepared = _prepare_correction(chat_id, user)
    if not prepared:
        return
    access_token, (row_number, row_values) = prepared
    fecha, monto, categoria_vieja, descripcion, _metodo_viejo = (list(row_values) + [""] * 5)[:5]

    nueva_fila = [fecha, monto, categoria_vieja, descripcion, method]
    try:
        update_row(access_token, user["spreadsheet_id"], row_number, nueva_fila)
    except Exception as exc:  # noqa: BLE001
        print(f"Error corrigiendo método de pago en Sheets: {exc}")
        send_message(chat_id, "Tuve un problema corrigiendo ese gasto. Intenta de nuevo en un momento.")
        return

    send_message(chat_id, f"✅ Corregido: método de pago ahora es {method}")


def handle_start(chat_id):
    existing_user = get_user(str(chat_id))
    if existing_user:
        send_message(
            chat_id,
            "Ya tienes una cuenta conectada y tu hoja de gastos existente sigue "
            "activa — no hace falta volver a autorizar.\n"
            "Si necesitas reconectar tu acceso (por ejemplo, lo revocaste desde "
            "tu cuenta de Google), usa /reautorizar en vez de /start.",
            reply_markup=build_main_menu(),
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

    fecha, monto, categoria, descripcion, metodo_pago = (deleted_row + [""] * 5)[:5]
    monto_str = f"{float(monto):.2f}" if monto != "" else "?"
    metodo_str = f" ({metodo_pago})" if metodo_pago else ""
    send_message(
        chat_id,
        f"🗑️ Deshecho: ${monto_str} — {categoria}{metodo_str}\n({descripcion}, {fecha})",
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


def _formato_lista_categorias(categories: dict) -> str:
    """Texto de '📂 Tus categorías: ...', compartido entre /categorias (texto) y el submenú de botones (Fase 5)."""
    lines = ["📂 Tus categorías:"]
    for name, keywords in categories.items():
        if keywords:
            preview = ", ".join(keywords[:5])
            extra = f" (+{len(keywords) - 5} más)" if len(keywords) > 5 else ""
            lines.append(f"• {name}: {preview}{extra}")
        else:
            lines.append(f"• {name}: (sin palabras clave aún)")
    return "\n".join(lines)


def _send_categories_list(chat_id, categories: dict):
    lines = [
        _formato_lista_categorias(categories),
        "",
        "Agregar: /categorias agregar <nombre>",
        "Eliminar: /categorias eliminar <nombre>",
        "Renombrar: /categorias renombrar <vieja>, <nueva>",
    ]
    send_message(chat_id, "\n".join(lines), reply_markup=build_categorias_menu())


def handle_expense_message(chat_id, text):
    user = get_user(str(chat_id))
    if not user:
        send_message(
            chat_id,
            "Antes de registrar gastos, necesito que autorices el acceso "
            "a tu Google Sheet. Manda /start para empezar.",
        )
        return

    # ¿Hay una pregunta pendiente (categoría o método de pago)? Si sí,
    # este mensaje se interpreta SIEMPRE como la respuesta (a menos que
    # ya haya expirado).
    pending = user.get("pending_expense")
    if pending:
        if _pending_is_valid(pending):
            _resolve_pending_step(chat_id, user, pending, answer=text)
            return
        else:
            # Expiró sin respuesta: se descarta en silencio y este mensaje
            # se procesa como un gasto nuevo, no como una respuesta vieja.
            clear_pending_expense(str(chat_id))

    _process_expense_text(chat_id, user, text, fecha=fecha_hoy_iso())


def handle_ayer(chat_id, text):
    """Comando /ayer <gasto> (Fase D): registra un gasto con la fecha de ayer."""
    user = get_user(str(chat_id))
    if not user:
        send_message(
            chat_id,
            "Antes de registrar gastos, necesito que autorices el acceso "
            "a tu Google Sheet. Manda /start para empezar.",
        )
        return

    resto = text[len("/ayer"):].strip()
    if not resto:
        send_message(chat_id, "Uso: /ayer <gasto>, ej. /ayer Cena $200")
        return

    _process_expense_text(chat_id, user, resto, fecha=fecha_ayer_iso())


def handle_fecha(chat_id, text):
    """Comando /fecha DD/MM/AAAA <gasto> (Fase D): registra un gasto con una fecha específica."""
    user = get_user(str(chat_id))
    if not user:
        send_message(
            chat_id,
            "Antes de registrar gastos, necesito que autorices el acceso "
            "a tu Google Sheet. Manda /start para empezar.",
        )
        return

    parts = text.split(maxsplit=2)
    if len(parts) < 3:
        send_message(chat_id, "Uso: /fecha DD/MM/AAAA <gasto>, ej. /fecha 03/09/2026 Uber $80")
        return

    fecha_iso, error = parse_fecha_argumento(parts[1])
    if error:
        send_message(chat_id, error)
        return

    _process_expense_text(chat_id, user, parts[2], fecha=fecha_iso)


_PERIODOS_RESUMEN = {
    "semana": ("la semana", inicio_semana_iso),
    "mes": ("el mes", inicio_mes_iso),
    "año": ("el año", inicio_anio_iso),
    "ano": ("el año", inicio_anio_iso),  # por si el teclado no pone la ñ
    "anio": ("el año", inicio_anio_iso),
}


def handle_resumen(chat_id, text):
    """Comando /resumen semana|mes|año (Fase E): desglose de gastos por categoría y método de pago."""
    user = get_user(str(chat_id))
    if not user:
        send_message(chat_id, "Antes de ver un resumen, autoriza tu cuenta con /start.")
        return

    parts = text.split(maxsplit=1)
    if len(parts) < 2 or parts[1].strip().lower() not in _PERIODOS_RESUMEN:
        send_message(chat_id, "Uso: /resumen semana | mes | año")
        return

    etiqueta, inicio_fn = _PERIODOS_RESUMEN[parts[1].strip().lower()]
    fecha_inicio = inicio_fn()
    fecha_fin = fecha_hoy_iso()

    access_token = _get_valid_access_token(chat_id, user)
    if not access_token:
        return  # _get_valid_access_token ya le avisó qué pasó

    try:
        rows = get_all_rows(access_token, user["spreadsheet_id"])
    except Exception as exc:  # noqa: BLE001
        print(f"Error leyendo el Sheet para /resumen: {exc}")
        send_message(chat_id, "Tuve un problema leyendo tu Sheet. Intenta de nuevo en un momento.")
        return

    resumen = summarize(rows, fecha_inicio, fecha_fin)

    if resumen["cantidad"] == 0:
        send_message(chat_id, f"No tienes gastos registrados en {etiqueta} ({fecha_inicio} a {fecha_fin}).")
        return

    lineas = [f"📊 Resumen de {etiqueta} ({fecha_inicio} a {fecha_fin}):"]
    categorias_ordenadas = sorted(
        resumen["por_categoria"].items(), key=lambda kv: kv[1]["total"], reverse=True
    )
    for categoria, stats in categorias_ordenadas:
        plural = "s" if stats["cantidad"] != 1 else ""
        lineas.append(f"• {categoria}: ${stats['total']:.2f} ({stats['cantidad']} gasto{plural})")

    lineas.append(f"\nTotal: ${resumen['total']:.2f} ({resumen['cantidad']} gastos)")

    if resumen["por_metodo_pago"]:
        lineas.append("\nPor método de pago:")
        for metodo, monto in sorted(resumen["por_metodo_pago"].items(), key=lambda kv: -kv[1]):
            lineas.append(f"• {metodo}: ${monto:.2f}")

    send_message(chat_id, "\n".join(lineas))


def _process_expense_text(chat_id, user, text, fecha):
    """
    Núcleo compartido del registro de un gasto: extracción de monto,
    clasificación de categoría, y arranque de la resolución de método de
    pago. Parametrizado por `fecha` (Fase D) para poder reutilizarse
    tanto en el flujo normal (hoy) como en /ayer y /fecha.
    """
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

    # Clasificar con el diccionario de categorías del propio usuario.
    categories = _get_or_seed_categories(chat_id, user)
    category = classify(description, categories)

    if not category:
        # Sin coincidencia ("cae en Otros"): se pregunta una sola vez.
        existing_names = ", ".join(categories.keys()) if categories else "(ninguna todavía)"
        question_message_id = send_message(
            chat_id,
            f"¿Qué categoría es este gasto de ${amount:.2f}?\n"
            f"Tus categorías: {existing_names}\n"
            "Toca una de abajo, escribe una nueva (se crea sola), o manda "
            "/cancelar si no quieres registrar este gasto.",
            reply_markup=build_pendiente_categoria_menu(list(categories.keys())),
        )
        save_pending_expense(
            str(chat_id), amount, description,
            datetime.now(timezone.utc).isoformat(), step="categoria", fecha=fecha,
            question_message_id=question_message_id,
        )
        return

    _resolve_payment_and_finish(chat_id, user, amount, category, description, fecha)


def _resolve_payment_and_finish(chat_id, user, amount, category, description, fecha):
    """
    Resuelve el método de pago (Fase C3) y termina el registro:
    1. Si el mensaje lo menciona explícitamente -> se usa directo.
    2. Si no, pero el usuario ya tiene un default -> se usa ese, sin preguntar.
    3. Si no hay ni mención ni default -> se pregunta una sola vez, y esa
       respuesta se guarda como default para la próxima.
    """
    mentioned_method = detect_payment_method(description)
    if mentioned_method:
        _finish_registering_expense(chat_id, user, amount, category, description, mentioned_method, fecha)
        return

    default_method = user.get("default_payment_method")
    if default_method:
        _finish_registering_expense(chat_id, user, amount, category, description, default_method, fecha)
        return

    # Ni mención ni default: se pregunta, guardando ya la categoría y fecha resueltas.
    question_message_id = send_message(
        chat_id,
        f"¿Este gasto de ${amount:.2f} ({category}) fue en Efectivo o Tarjeta?\n"
        "Lo voy a recordar como tu opción por default para la próxima "
        "(puedes cambiarlo luego con /pago).",
        reply_markup=build_pendiente_pago_menu(),
    )
    save_pending_expense(
        str(chat_id), amount, description,
        datetime.now(timezone.utc).isoformat(), step="metodo_pago", category=category, fecha=fecha,
        question_message_id=question_message_id,
    )


def _pending_is_valid(pending: dict) -> bool:
    """Verifica que la pregunta pendiente no haya expirado (timeout sin respuesta)."""
    try:
        created_at = datetime.fromisoformat(pending["created_at"])
    except (KeyError, ValueError, TypeError):
        return False
    age = datetime.now(timezone.utc) - created_at
    return age <= timedelta(minutes=PENDING_EXPENSE_TIMEOUT_MINUTES)


def _quitar_teclado_de_pregunta(chat_id, pending: dict):
    """
    Quita el teclado inline del mensaje de la pregunta pendiente (Fase
    F4.1) en cuanto ya se respondió —por botón o por texto—, para que no
    se quede un menú de botones "vivo" pero inútil en el chat. Si el
    pendiente es de antes de este campo, o si `send_message` falló al
    mandar la pregunta, simplemente no hay nada que quitar.
    """
    message_id = pending.get("question_message_id")
    if message_id is None:
        return
    try:
        # DynamoDB regresa cualquier número como Decimal, no int — y
        # Decimal no es serializable a JSON. Sin este int(...), la llamada
        # a Telegram truena en silencio (atrapada aquí abajo) y el
        # teclado nunca se quita, aunque el gasto sí se registre bien.
        edit_message_reply_markup(chat_id, int(message_id), remove_keyboard())
    except Exception as exc:  # noqa: BLE001
        print(f"No se pudo quitar el teclado del mensaje {message_id}: {exc}")


def _resolve_pending_step(chat_id, user, pending, answer: str):
    step = pending.get("step", "categoria")  # compatibilidad con pendientes de antes de la Fase C3
    amount = float(pending["amount"])  # DynamoDB regresa Decimal, se convierte antes de usarlo
    description = pending["description"]
    fecha = pending.get("fecha") or fecha_hoy_iso()  # compatibilidad con pendientes de antes de la Fase D

    if step == "categoria":
        answer = answer.strip()
        if not answer:
            send_message(chat_id, "¿Qué categoría le pongo a ese gasto? Escribe un nombre (uno nuevo está bien).")
            return

        categories = _get_or_seed_categories(chat_id, user)
        category = _find_category_key(categories, answer) or answer  # si no existe, se crea con ese nombre

        learn(categories, description, category)
        save_categories(str(chat_id), categories)
        clear_pending_expense(str(chat_id))
        _quitar_teclado_de_pregunta(chat_id, pending)

        _resolve_payment_and_finish(chat_id, user, amount, category, description, fecha)
        return

    if step == "metodo_pago":
        method = normalize_payment_answer(answer)
        if not method:
            send_message(chat_id, "No reconocí esa opción. Responde 'efectivo' o 'tarjeta'.")
            return

        category = pending.get("category", "Otros")
        save_default_payment_method(str(chat_id), method)
        clear_pending_expense(str(chat_id))
        _quitar_teclado_de_pregunta(chat_id, pending)

        _finish_registering_expense(chat_id, user, amount, category, description, method, fecha)
        return

    # step desconocido (no debería pasar): se descarta por seguridad.
    print(f"pending_expense con step desconocido: {step!r}")
    clear_pending_expense(str(chat_id))
    send_message(chat_id, "Tuve un problema con tu gasto pendiente. Intenta registrarlo de nuevo.")


def _finish_registering_expense(chat_id, user, amount, category, description, payment_method, fecha):
    try:
        refresh_token = encryption.decrypt(user["refresh_token"])
        tokens = google_oauth.refresh_access_token(refresh_token)
        access_token = tokens["access_token"]
    except Exception as exc:  # noqa: BLE001
        # A diferencia de _get_valid_access_token (usada por /deshacer y
        # /corregir, donde no hay nada que "perder"), aquí ya tenemos
        # categoría y método de pago totalmente resueltos — en vez de
        # descartarlos, se guardan para reintentar solos en cuanto el
        # usuario haga /reautorizar (ver handle_oauth_callback).
        print(f"Error refrescando el access token (posible revocación): {exc}")
        save_pending_retry(str(chat_id), amount, category, description, payment_method, fecha)
        send_message(
            chat_id,
            "Tu acceso a Google expiró o fue revocado. Ya guardé los datos de "
            "este gasto — manda /reautorizar y lo registro automáticamente en "
            "cuanto reconectes tu cuenta (no hace falta que lo vuelvas a escribir).",
        )
        return

    if not user.get("sheet_migrated"):
        # Migración del esquema viejo de 4 columnas (Fase C3): se hace una
        # sola vez por usuario, no en cada gasto.
        try:
            ensure_payment_method_column(access_token, user["spreadsheet_id"])
            mark_sheet_migrated(str(chat_id))
        except Exception as exc:  # noqa: BLE001
            print(f"No se pudo migrar el encabezado del Sheet a 5 columnas: {exc}")
            # No se detiene el registro por esto — en el peor caso, la
            # columna de método de pago queda sin encabezado esta vez.

    row = [fecha, amount, category, description, payment_method]

    try:
        append_expense_row(access_token, user["spreadsheet_id"], row)
    except Exception as exc:  # noqa: BLE001
        print(f"Error escribiendo en Sheets: {exc}")
        send_message(chat_id, "Tuve un problema guardando tu gasto. Intenta de nuevo en un momento.")
        return

    send_message(
        chat_id,
        f"✅ Registrado: ${amount:.2f} — {category} ({payment_method})\n({description})",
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


def _attempt_pending_retries(chat_id, user: dict, access_token: str):
    """
    Reintenta automáticamente los gastos que quedaron guardados como
    pendientes porque el token había expirado/sido revocado (Fase C4).
    Se llama justo después de una reautorización exitosa, reutilizando el
    access_token recién obtenido del intercambio de código — no hace
    falta refrescar de nuevo.
    """
    retries = user.get("pending_retries")
    if not retries:
        return

    spreadsheet_id = user["spreadsheet_id"]
    migrated = user.get("sheet_migrated", False)

    exitosos = []
    fallidos = []

    for retry in retries:
        amount = float(retry["amount"])
        category = retry["category"]
        description = retry["description"]
        payment_method = retry["payment_method"]

        try:
            if not migrated:
                ensure_payment_method_column(access_token, spreadsheet_id)
                mark_sheet_migrated(str(chat_id))
                migrated = True

            fecha = retry.get("fecha") or fecha_hoy_iso()  # compatibilidad con reintentos de antes de la Fase D
            row = [fecha, amount, category, description, payment_method]
            append_expense_row(access_token, spreadsheet_id, row)
            exitosos.append(retry)
        except Exception as exc:  # noqa: BLE001
            print(f"Error reintentando un gasto pendiente tras reautorizar: {exc}")
            fallidos.append(retry)

    if fallidos:
        save_pending_retries(str(chat_id), fallidos)
    else:
        clear_pending_retries(str(chat_id))

    if exitosos:
        resumen = "\n".join(
            f"• ${float(r['amount']):.2f} — {r['category']} ({r['payment_method']})"
            for r in exitosos
        )
        plural = "s" if len(exitosos) > 1 else ""
        send_message(chat_id, f"✅ También registré el/los gasto{plural} que había(n) quedado pendiente(s):\n{resumen}")

    if fallidos:
        send_message(
            chat_id,
            f"⚠️ {len(fallidos)} gasto(s) pendiente(s) no se pudieron registrar de nuevo. "
            "Manda /reautorizar otra vez, o regístralos manualmente si el problema persiste.",
        )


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
            send_message(chat_id, confirmation_text, reply_markup=build_main_menu())
            _attempt_pending_retries(chat_id, existing_user, access_token)
        else:
            spreadsheet_id, sheet_id = create_expense_sheet(access_token)
            save_user(chat_id, encrypted_refresh_token, spreadsheet_id, sheet_id)
            confirmation_text = (
                "¡Listo! Ya creé tu Google Sheet de gastos. A partir de ahora, "
                "mándame tus gastos en lenguaje natural (ej. 'Almuerzo $15')."
            )
            send_message(chat_id, confirmation_text, reply_markup=build_main_menu())

        return {
            "statusCode": 200,
            "headers": {"Content-Type": "text/html; charset=utf-8"},
            "body": "<h1>Autorización completa</h1><p>Ya puedes volver a Telegram.</p>",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"Error en el callback de OAuth: {exc}")
        return {"statusCode": 500, "body": "Ocurrió un error procesando la autorización."}


# Definidos hasta el final del módulo porque referencian funciones (handle_undo,
# handle_reauth, etc.) declaradas más arriba; handle_callback_query solo las
# consulta en el momento del tap del usuario, así que el orden aquí no importa
# para su funcionamiento, pero sí para que el nombre exista al momento de
# construir este diccionario.

# Acciones del menú principal (Fase 2) que ya no necesitan ningún dato
# adicional del usuario: se resuelven igual que su comando de texto
# equivalente, con el mismo chat_id que llegaría en el mensaje.
_MENU_ACCIONES_LISTAS = {
    "deshacer": handle_undo,
    "reautorizar": handle_reauth,
    "ayuda": lambda chat_id: send_message(chat_id, HELP_TEXT, reply_markup=build_main_menu()),
}
