# `src/storage/dynamo_client.py`

Acceso a la tabla de DynamoDB `telegram-expense-bot-tokens`, que guarda por
`chat_id` el refresh token cifrado, el `spreadsheet_id` y el `sheet_id`
del usuario.

## Funciones

### `save_user(chat_id, encrypted_refresh_token, spreadsheet_id, sheet_id=0, categories=None) -> None`
Guarda (o sobreescribe por completo) el registro del usuario. Se usa solo
cuando el usuario **no existía antes** (primera autorización) — ver
`handler.handle_oauth_callback`. Si no se pasa `categories`, se usa
`DEFAULT_CATEGORIES` (Fase B) — todo usuario nuevo queda con categorías
precargadas desde el primer momento.

### `save_categories(chat_id, categories: dict) -> None`
Guarda/reemplaza el diccionario completo `{categoría: [palabras_clave]}`
del usuario. Usado por el comando `/categorias` (Fase B) para agregar,
eliminar y renombrar categorías.

### `DEFAULT_CATEGORIES`
Diccionario constante con el set inicial de categorías/palabras clave
para usuarios nuevos (mismo contenido que el `CATEGORY_KEYWORDS` global
que existía en `extraction/parser.py` antes de la Fase B).

### `get_user(chat_id: str) -> dict | None`
Regresa el `Item` guardado para ese `chat_id`, o `None` si no existe (por
ejemplo, si el usuario nunca ha ejecutado `/start`).

### `update_sheet_id(chat_id, sheet_id) -> None`
Actualiza únicamente el campo `sheet_id`, sin tocar el resto del
registro. Se usa para autocorregir registros viejos que se crearon antes
de que `create_expense_sheet` empezara a capturar este dato (ver
`docs/modulos/sheets-sheets_client.md`).

### `update_refresh_token(chat_id, encrypted_refresh_token) -> None`
Actualiza únicamente el `refresh_token`, sin tocar `spreadsheet_id` ni
`sheet_id`. Se usa en el flujo de `/reautorizar`: cuando un usuario ya
existente vuelve a autorizar (por ejemplo, tras revocar el acceso), se
actualiza su token de acceso **sin crear un Sheet nuevo** ni perder el
histórico — ver `handler.handle_oauth_callback`.

## Esquema de la tabla
- Partition key: `chat_id` (String)
- Atributos: `refresh_token` (cifrado), `spreadsheet_id`, `sheet_id`

## Permisos requeridos
El rol de ejecución de Lambda (`telegram-expense-bot-lambda-role`) necesita
permisos sobre DynamoDB. Actualmente tiene `AmazonDynamoDBFullAccess`
(pendiente de restringir a la tabla específica — ver
`docs/fases/fase-10-despliegue-final.md`, sección de pendientes conocidos).
El usuario IAM del desarrollador (no root) tiene, en cambio, permisos ya
acotados a esta tabla específica — ver
`infra/iam-policy-telegram-expense-bot.json`.
