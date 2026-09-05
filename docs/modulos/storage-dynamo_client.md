# `src/storage/dynamo_client.py`

Acceso a la tabla de DynamoDB `telegram-expense-bot-tokens`, que guarda por
`chat_id` el refresh token cifrado y el `spreadsheet_id` del usuario.

## Funciones

### `save_user(chat_id: str, encrypted_refresh_token: str, spreadsheet_id: str) -> None`
Guarda (o sobreescribe) el registro del usuario.

### `get_user(chat_id: str) -> dict | None`
Regresa el `Item` guardado para ese `chat_id`, o `None` si no existe (por
ejemplo, si el usuario nunca ha ejecutado `/start`).

## Esquema de la tabla
- Partition key: `chat_id` (String)
- Atributos: `refresh_token` (cifrado), `spreadsheet_id`

## Variables de entorno usadas
`DYNAMODB_TABLE_NAME` (default: `telegram-expense-bot-tokens`).

## Permisos requeridos
El rol de ejecución de Lambda (`telegram-expense-bot-lambda-role`) necesita
permisos sobre DynamoDB. Actualmente tiene `AmazonDynamoDBFullAccess`
(pendiente de restringir a la tabla específica como mejora de seguridad).
