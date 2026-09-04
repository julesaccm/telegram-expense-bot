"""
Acceso a la tabla de DynamoDB que guarda, por chat_id, el refresh token
(cifrado) y el spreadsheet_id del usuario.
"""

import os
import boto3

TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME", "telegram-expense-bot-tokens")

_dynamodb = boto3.resource("dynamodb")
_table = _dynamodb.Table(TABLE_NAME)


def save_user(chat_id: str, encrypted_refresh_token: str, spreadsheet_id: str, sheet_id: int = 0) -> None:
    _table.put_item(Item={
        "chat_id": str(chat_id),
        "refresh_token": encrypted_refresh_token,
        "spreadsheet_id": spreadsheet_id,
        "sheet_id": sheet_id,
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
