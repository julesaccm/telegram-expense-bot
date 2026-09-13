# `src/storage/dynamo_client.py`

Acceso a la tabla de DynamoDB `telegram-expense-bot-tokens`, que guarda por
`chat_id` el refresh token cifrado, el `spreadsheet_id`, el `sheet_id`,
las categorías personalizadas del usuario, y su gasto pendiente (Fase C2)
si hay una pregunta de categoría sin responder.

## Nota de diseño: `_get_table()` sin caché
A diferencia de una primera versión de este módulo, el recurso de
DynamoDB **no se cachea a nivel de módulo** — `_get_table()` lo crea en
cada llamada. Cachearlo causó un bug real de aislamiento entre pruebas
automatizadas con `moto` (mismo problema, y misma solución, que el fix de
lectura perezosa en `oauth/encryption.py` — ver
`docs/fases/fase-14-clasificacion-flujo.md`). El costo de no cachear es
mínimo: crear el objeto es una operación local, no hace ninguna llamada
de red.

## Funciones

### `save_user(chat_id, encrypted_refresh_token, spreadsheet_id, sheet_id=0, categories=None) -> None`
Guarda (o sobreescribe por completo) el registro del usuario. Se usa solo
cuando el usuario **no existía antes** (primera autorización) — ver
`handler.handle_oauth_callback`. Si no se pasa `categories`, se usa
`DEFAULT_CATEGORIES` (Fase B) — todo usuario nuevo queda con categorías
precargadas desde el primer momento.

### `save_categories(chat_id, categories: dict) -> None`
Guarda/reemplaza el diccionario completo `{categoría: [palabras_clave]}`
del usuario. Usado por `/categorias` y por el flujo de aprendizaje
automático (Fase C2, tras resolver una pregunta de categoría pendiente).

### `save_pending_expense(chat_id, amount, description, created_at) -> None`
Guarda un gasto a medias (monto y descripción ya resueltos, esperando que
el usuario aclare la categoría). `created_at` es un ISO8601 en UTC, usado
para expirarlo (ver `handler.PENDING_EXPENSE_TIMEOUT_MINUTES`).

**Nota sobre tipos:** DynamoDB no acepta `float` directamente — `amount`
se convierte a `Decimal` (pasando primero por `str` para no arrastrar
imprecisión de punto flotante). Quien lea `pending_expense` de vuelta
debe convertir explícitamente con `float(...)` antes de usarlo (por
ejemplo, para escribirlo en Sheets vía JSON, que no sabe serializar
`Decimal`).

### `clear_pending_expense(chat_id) -> None`
Elimina el gasto pendiente del usuario (ya se resolvió, se canceló, o
expiró). Usa `REMOVE` en vez de `SET` a un valor vacío, para que el
atributo desaparezca por completo del ítem.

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
- Atributos: `refresh_token` (cifrado), `spreadsheet_id`, `sheet_id`,
  `categories` (mapa `{categoría: [palabras_clave]}`), `pending_expense`
  (mapa opcional: `amount`/`description`/`created_at`, solo presente
  mientras hay una pregunta de categoría sin responder)

## Permisos requeridos
El rol de ejecución de Lambda (`telegram-expense-bot-lambda-role`) necesita
permisos sobre DynamoDB. Actualmente tiene `AmazonDynamoDBFullAccess`
(pendiente de restringir a la tabla específica — ver
`docs/fases/fase-10-despliegue-final.md`, sección de pendientes conocidos).
El usuario IAM del desarrollador (no root) tiene, en cambio, permisos ya
acotados a esta tabla específica — ver
`infra/iam-policy-telegram-expense-bot.json`.
