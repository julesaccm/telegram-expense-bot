"""
Acceso a la tabla de DynamoDB que guarda, por chat_id, el refresh token
(cifrado), el spreadsheet_id, el sheet_id, las categorías personalizadas
(con sus palabras clave) del usuario, y el gasto pendiente (Fase C2) si
hay una pregunta de categoría sin responder.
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


def save_pending_expense(chat_id: str, amount: float, description: str, created_at: str) -> None:
    """
    Guarda un gasto a medias (monto y descripción ya resueltos, esperando
    que el usuario responda de qué categoría es). `created_at` es un
    ISO8601 en UTC, usado para expirarlo si nunca se responde (Fase C2).

    Nota: DynamoDB no acepta `float` directamente (exige `Decimal`) — se
    convierte pasando primero por `str` para no arrastrar imprecisión de
    punto flotante binario hacia el Decimal.
    """
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET pending_expense = :pending",
        ExpressionAttributeValues={
            ":pending": {
                "amount": Decimal(str(amount)),
                "description": description,
                "created_at": created_at,
            }
        },
    )


def clear_pending_expense(chat_id: str) -> None:
    """Elimina el gasto pendiente del usuario (ya se resolvió, se canceló, o expiró)."""
    _get_table().update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="REMOVE pending_expense",
    )
