"""
Acceso a la tabla de DynamoDB que guarda, por chat_id, el refresh token
(cifrado), el spreadsheet_id, el sheet_id, las categorías personalizadas
(con sus palabras clave), el método de pago por default, si el Sheet ya
tiene la columna de método de pago migrada (Fase C3), y el gasto
pendiente (Fase C2/C3) si hay una pregunta sin responder.
"""

import os
from decimal import Decimal
import boto3


def _get_table():
    """
    Crea el recurso de DynamoDB en cada llamada (no se cachea a nivel de
    módulo). Igual que el fix de lectura perezosa en oauth/encryption.py:
    cachear esto al importar causaba un bug real de aislamiento entre
    pruebas automatizadas (con moto) — si el módulo se importaba antes de
    que el mock de AWS estuviera activo, quedaba 'amarrado' a credenciales
    reales para el resto del proceso. El costo de no cachear es mínimo
    (crear el objeto es local, no hace ninguna llamada de red).
    """
    table_name = os.environ.get("DYNAMODB_TABLE_NAME", "telegram-expense-bot-tokens")
    return boto3.resource("dynamodb").Table(table_name)


# Set inicial de categorías/palabras clave para usuarios nuevos (mismo
# contenido que el CATEGORY_KEYWORDS global que existía antes de la Fase
# B — ahora es un punto de partida por usuario, no una lista fija global).
# El usuario puede editar esto libremente con /categorias.
DEFAULT_CATEGORIES = {
    "Comida": ["almuerzo", "comida", "cena", "desayuno", "restaurante", "cafe", "snack", "antojo"],
    "Transporte": ["uber", "taxi", "gasolina", "camion", "metro", "peaje", "estacionamiento", "didi"],
    "Entretenimiento": ["cine", "netflix", "spotify", "salida", "boletos", "concierto", "videojuego"],
    "Salud": ["farmacia", "medicina", "doctor", "consulta", "hospital"],
    "Servicios": ["luz", "agua", "internet", "renta", "telefono"],
    "Otros": [],
}


def save_user(
    chat_id: str,
    encrypted_refresh_token: str,
    spreadsheet_id: str,
    sheet_id: int = 0,
    categories: dict | None = None,
) -> None:
    _get_table().put_item(Item={
        "chat_id": str(chat_id),
        "refresh_token": encrypted_refresh_token,
        "spreadsheet_id": spreadsheet_id,
        "sheet_id": sheet_id,
        "categories": categories if categories is not None else dict(DEFAULT_CATEGORIES),
    })


def get_user(chat_id: str) -> dict | None:
    response = _get_table().get_item(Key={"chat_id": str(chat_id)})
    return response.get("Item")


def update_sheet_id(chat_id: str, sheet_id: int) -> None:
    """Corrige/completa el sheet_id de un usuario ya existente, sin tocar el resto de sus datos."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET sheet_id = :sheet_id",
        ExpressionAttributeValues={":sheet_id": sheet_id},
    )


def update_refresh_token(chat_id: str, encrypted_refresh_token: str) -> None:
    """Actualiza solo el refresh_token (caso: reautorización), sin tocar spreadsheet_id/sheet_id."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET refresh_token = :refresh_token",
        ExpressionAttributeValues={":refresh_token": encrypted_refresh_token},
    )


def save_categories(chat_id: str, categories: dict) -> None:
    """Guarda/reemplaza el diccionario completo {categoria: [palabras_clave]} del usuario."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET categories = :categories",
        ExpressionAttributeValues={":categories": categories},
    )


def save_pending_expense(
    chat_id: str,
    amount: float,
    description: str,
    created_at: str,
    step: str = "categoria",
    category: str | None = None,
    fecha: str | None = None,
    question_message_id: int | None = None,
) -> None:
    """
    Guarda un gasto a medias, esperando una respuesta del usuario.
    `step` indica qué se está preguntando: "categoria" (Fase C2) o
    "metodo_pago" (Fase C3, cuando la categoría ya se resolvió pero no
    hay mención explícita ni default de método de pago). `category` solo
    aplica cuando `step="metodo_pago"` (la categoría ya resuelta, para no
    perderla al pasar al siguiente paso). `fecha` (Fase D, "YYYY-MM-DD")
    conserva la fecha real del gasto (hoy, ayer, o una específica vía
    /fecha) mientras se espera la respuesta — sin esto, un gasto de
    /ayer que necesita preguntar categoría perdería la fecha correcta.
    `created_at` es un ISO8601 en UTC, usado para expirar el pendiente si
    nunca se responde (no confundir con `fecha`, que es la fecha del
    gasto en sí). `question_message_id` (Fase F4.1) es el `message_id` del
    mensaje de la pregunta (el que trae los botones), para poder
    quitarle el teclado en cuanto se responda — ver
    `handler._quitar_teclado_de_pregunta`.

    Nota: DynamoDB no acepta `float` directamente (exige `Decimal`) — se
    convierte pasando primero por `str` para no arrastrar imprecisión de
    punto flotante binario hacia el Decimal.
    """
    pending = {
        "amount": Decimal(str(amount)),
        "description": description,
        "created_at": created_at,
        "step": step,
    }
    if fecha is not None:
        pending["fecha"] = fecha
    if category is not None:
        pending["category"] = category
    if question_message_id is not None:
        pending["question_message_id"] = question_message_id

    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET pending_expense = :pending",
        ExpressionAttributeValues={":pending": pending},
    )


def clear_pending_expense(chat_id: str) -> None:
    """Elimina el gasto pendiente del usuario (ya se resolvió, se canceló, o expiró)."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="REMOVE pending_expense",
    )


def save_pending_category_action(chat_id: str, action_type: str, created_at: str, vieja: str | None = None) -> None:
    """
    Guarda una acción de administración de categorías a medias, esperando
    texto libre del usuario (Fase F5). `action_type` es "agregar" o
    "renombrar" — las dos únicas acciones de /categorias que no se pueden
    resolver con un botón porque necesitan un nombre que todavía no
    existe. `vieja` solo aplica a "renombrar": la categoría que se está
    renombrando (para saber cuál sobreescribir cuando llegue el nombre
    nuevo). `created_at` es un ISO8601 en UTC, para expirar el pendiente
    si nunca se responde — mismo criterio que `pending_expense`.
    """
    pending = {"type": action_type, "created_at": created_at}
    if vieja is not None:
        pending["vieja"] = vieja

    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET pending_category_action = :pending",
        ExpressionAttributeValues={":pending": pending},
    )


def clear_pending_category_action(chat_id: str) -> None:
    """Elimina la acción de categorías pendiente (ya se resolvió, se canceló, o expiró)."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="REMOVE pending_category_action",
    )


def save_default_payment_method(chat_id: str, method: str) -> None:
    """Guarda el método de pago por default del usuario ('Efectivo' o 'Tarjeta')."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET default_payment_method = :method",
        ExpressionAttributeValues={":method": method},
    )


def mark_sheet_migrated(chat_id: str) -> None:
    """
    Marca que el Sheet del usuario ya tiene la columna 'Método de pago'
    en el encabezado (Fase C3), para no volver a verificarlo en cada
    gasto — solo se hace una vez por usuario.
    """
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET sheet_migrated = :true_val",
        ExpressionAttributeValues={":true_val": True},
    )


def save_pending_retry(
    chat_id: str, amount: float, category: str, description: str, payment_method: str, fecha: str,
) -> None:
    """
    Agrega un gasto totalmente resuelto (monto, categoría, descripción,
    método de pago, y fecha real del gasto) a la lista de reintentos
    pendientes (Fase C4): se usa cuando el guardado en Sheets falla
    porque el token de Google expiró/fue revocado justo en ese momento.
    Se guarda en lugar de perderse, para reintentarlo automáticamente en
    cuanto el usuario haga /reautorizar (ver
    `handler._attempt_pending_retries`).

    `fecha` (Fase D) es la fecha real en que ocurrió el gasto (hoy, ayer,
    o una fecha específica) — se conserva tal cual para cuando se
    reintente, que puede ser días después, para no terminar registrando
    el gasto con la fecha equivocada (el día del reintento en vez del día
    real del gasto).

    Se AGREGA a una lista (no se sobreescribe) por si el usuario intenta
    registrar más de un gasto mientras el token sigue inválido — así no
    se pierde el primero cuando falla el segundo.
    """
    item = {
        "amount": Decimal(str(amount)),
        "category": category,
        "description": description,
        "payment_method": payment_method,
        "fecha": fecha,
    }
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET pending_retries = list_append(if_not_exists(pending_retries, :empty), :item)",
        ExpressionAttributeValues={":item": [item], ":empty": []},
    )


def save_pending_retries(chat_id: str, retries: list) -> None:
    """Reemplaza la lista completa de reintentos pendientes (usado para dejar solo los que aún fallaron)."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET pending_retries = :retries",
        ExpressionAttributeValues={":retries": retries},
    )


def clear_pending_retries(chat_id: str) -> None:
    """Elimina la lista de reintentos pendientes por completo (todos se resolvieron)."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="REMOVE pending_retries",
    )
