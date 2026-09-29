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

### `save_pending_expense(chat_id, amount, description, created_at, step="categoria", category=None, fecha=None, question_message_id=None) -> None`
Guarda un gasto a medias, esperando una respuesta. `step` indica qué se
está preguntando: `"categoria"` (Fase C2) o `"metodo_pago"` (Fase C3,
cuando la categoría ya se resolvió pero falta el método de pago).
`category` solo aplica con `step="metodo_pago"`, para no perder la
categoría ya resuelta al pasar al siguiente paso. `fecha` (Fase D,
`"YYYY-MM-DD"`) conserva la fecha real del gasto (hoy, ayer, o una
específica vía `/fecha`) mientras se espera la respuesta.
`question_message_id` (corrección posterior a la Fase F4) es el
`message_id` del mensaje de la pregunta —el que trae los botones—, para
poder quitarle el teclado en cuanto se responda (ver
`handler._quitar_teclado_de_pregunta`); viene de lo que regresa
`telegram.bot.send_message` al mandar la pregunta.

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

### `save_pending_category_action(chat_id, action_type, created_at, vieja=None) -> None`
Fase F5. Guarda una acción de administración de categorías a medias,
esperando texto libre del usuario: `action_type` es `"agregar"` o
`"renombrar"` — las dos únicas acciones de `/categorias` que no se pueden
resolver con un botón porque necesitan un nombre que todavía no existe
(`"eliminar"` sí queda 100% resuelto por botón, ver
`docs/fases/fase-20-botones-inline.md`). `vieja` solo aplica a
`"renombrar"`: la categoría que se está renombrando, para saber cuál
sobreescribir cuando llegue el nombre nuevo. `created_at` sigue el mismo
criterio de expiración que `pending_expense`.

### `clear_pending_category_action(chat_id) -> None`
Elimina la acción de categorías pendiente (ya se resolvió, se canceló, o
expiró). Mismo patrón que `clear_pending_expense`.

### `save_default_payment_method(chat_id, method) -> None`
Guarda el método de pago por default del usuario (`"Efectivo"` o
`"Tarjeta"`). Se actualiza automáticamente la primera vez que el usuario
responde la pregunta de método de pago, o manualmente con `/pago default`.

### `mark_sheet_migrated(chat_id) -> None`
Marca que el Sheet del usuario ya tiene la columna "Método de pago" en
el encabezado (Fase C3), para que `ensure_payment_method_column` no se
vuelva a llamar en cada gasto — solo una vez por usuario.

### `save_pending_retry(chat_id, amount, category, description, payment_method, fecha) -> None`
Agrega (no sobreescribe) un gasto totalmente resuelto a la lista de
reintentos pendientes (Fase C4) — se usa cuando el guardado en Sheets
falla por un token de Google inválido/revocado, justo cuando ya se tenía
todo resuelto. Usa `list_append` con `if_not_exists` de DynamoDB, para
no perder gastos anteriores si el usuario intenta registrar más de uno
mientras el token sigue fallando. Probado explícitamente con `moto`
para confirmar que un segundo elemento no borra al primero. `fecha`
(Fase D) conserva la fecha real del gasto — importante porque el
reintento puede ocurrir días después, y no debe registrarse con la
fecha del día del reintento en vez de la fecha real del gasto.

### `save_pending_retries(chat_id, retries: list) -> None`
Reemplaza la lista completa (usado tras un reintento parcial: se guardan
solo los que volvieron a fallar).

### `clear_pending_retries(chat_id) -> None`
Elimina la lista completa (todos los reintentos se resolvieron).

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
  `categories` (mapa `{categoría: [palabras_clave]}`),
  `default_payment_method` (`"Efectivo"` | `"Tarjeta"`, opcional),
  `sheet_migrated` (booleano, opcional — Fase C3), `pending_expense`
  (mapa opcional: `amount`/`description`/`created_at`/`step`/`category`
  opcional/`fecha` opcional — Fase D, solo presente mientras hay una
  pregunta sin responder), `pending_category_action` (mapa opcional:
  `type`/`created_at`/`vieja` opcional — Fase F5, solo presente mientras
  se espera el nombre nuevo de un Agregar/Renombrar arrancado por botón),
  `pending_retries` (lista opcional de gastos
  totalmente resueltos, con su `fecha` real, que fallaron por token
  inválido — Fase C4/D, ver
  `docs/fases/fase-17-corregir-y-reintento.md` y
  `docs/fases/fase-18-fechas-pasadas.md`)

## Permisos requeridos
El rol de ejecución de Lambda (`telegram-expense-bot-lambda-role`) necesita
permisos sobre DynamoDB. Actualmente tiene `AmazonDynamoDBFullAccess`
(pendiente de restringir a la tabla específica — ver
`docs/fases/fase-10-despliegue-final.md`, sección de pendientes conocidos).
El usuario IAM del desarrollador (no root) tiene, en cambio, permisos ya
acotados a esta tabla específica — ver
`infra/iam-policy-telegram-expense-bot.json`.
