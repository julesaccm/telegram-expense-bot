"""
Acceso a la tabla de DynamoDB que guarda, por chat_id, el refresh token
(cifrado), el spreadsheet_id, el sheet_id, y las categorías
personalizadas (con sus palabras clave) del usuario.
"""

import os
import boto3

TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME", "telegram-expense-bot-tokens")

_dynamodb = boto3.resource("dynamodb")
_table = _dynamodb.Table(TABLE_NAME)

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
    _table.put_item(Item={
        "chat_id": str(chat_id),
        "refresh_token": encrypted_refresh_token,
        "spreadsheet_id": spreadsheet_id,
        "sheet_id": sheet_id,
        "categories": categories if categories is not None else dict(DEFAULT_CATEGORIES),
    })


def get_user(chat_id: str) -> dict | None:
    response = _table.get_item(Key={"chat_id": str(chat_id)})
    return response.get("Item")


def update_sheet_id(chat_id: str, sheet_id: int) -> None:
    """Corrige/completa el sheet_id de un usuario ya existente, sin tocar el resto de sus datos."""
    _table.update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET sheet_id = :sheet_id",
        ExpressionAttributeValues={":sheet_id": sheet_id},
    )


def update_refresh_token(chat_id: str, encrypted_refresh_token: str) -> None:
    """Actualiza solo el refresh_token (caso: reautorización), sin tocar spreadsheet_id/sheet_id."""
    _table.update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET refresh_token = :refresh_token",
        ExpressionAttributeValues={":refresh_token": encrypted_refresh_token},
    )


def save_categories(chat_id: str, categories: dict) -> None:
    """Guarda/reemplaza el diccionario completo {categoria: [palabras_clave]} del usuario."""
    _table.update_item(
        Key={"chat_id": str(chat_id)},
        UpdateExpression="SET categories = :categories",
        ExpressionAttributeValues={":categories": categories},
    )
