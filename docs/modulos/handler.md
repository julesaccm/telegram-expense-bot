# `src/handler.py`

Punto de entrada de la función Lambda (configurado como
`handler.lambda_handler`). Recibe **todas** las solicitudes que llegan a la
Function URL y las enruta según método HTTP, path, y el texto del mensaje
de Telegram.

## Rutas

| Método | Path | Función |
| --- | --- | --- |
| `POST` | `/` | Webhook de Telegram → `handle_telegram_webhook` |
| `GET` | `/oauth/callback` | Callback de OAuth de Google → `handle_oauth_callback` |

## Comandos de Telegram reconocidos (dentro de `handle_telegram_webhook`)

| Comando/texto | Función | Qué hace |
| --- | --- | --- |
| `/start` | `handle_start` | Conecta la cuenta (primera vez). Si ya existe una cuenta conectada, **no** genera un link nuevo ni crea un Sheet — avisa y sugiere `/reautorizar`. |
| `/reautorizar` | `handle_reauth` | Genera el link de autorización de Google, sin importar si ya existía cuenta. Usado tanto para primera vez como para reconectar tras una revocación. |
| `/deshacer` | `handle_undo` | Borra el último gasto registrado. |
| `/categorias` | `handle_categorias` | Ver/administrar categorías personalizadas (Fase B): listar, agregar, eliminar, renombrar. Autocorrige usuarios viejos sin `categories` guardado. |
| `/ayuda` | — (inline) | Envía `HELP_TEXT` con la lista de comandos. |
| *(cualquier otro texto)* | `handle_expense_message` | Se interpreta como un gasto a registrar. |

Todo el bloque de enrutamiento de comandos está envuelto en un
`try/except` general: si algo inesperado falla, se loguea en CloudWatch y
se le manda al usuario un mensaje de error genérico, pero **siempre se
regresa `statusCode: 200` a Telegram** — evita que Telegram reintente la
entrega del mismo mensaje (lo que podría duplicar un gasto si el error
ocurrió después de escribir en el Sheet pero antes de confirmar).

## Funciones principales

### `lambda_handler(event, context)`
Lee `event["requestContext"]["http"]["method"]` y `event["rawPath"]` para
decidir si es un webhook de Telegram o un callback de OAuth.

### `handle_telegram_webhook(event)`
1. Valida el header `X-Telegram-Bot-Api-Secret-Token` contra
   `TELEGRAM_WEBHOOK_SECRET`. Si no coincide → `403`.
2. Parsea el `body` y extrae `chat_id` y `text`.
3. Enruta según la tabla de comandos de arriba.

### `handle_start(chat_id)`
Si `get_user(chat_id)` ya existe, avisa que hay una cuenta conectada y
sugiere `/reautorizar` en vez de generar un link nuevo. Si no existe,
delega en `handle_reauth`.

### `handle_reauth(chat_id)`
Genera el link de autorización (`google_oauth.build_auth_url`) y lo manda
al usuario. Es el único punto de entrada para iniciar el flujo OAuth,
usado tanto por `/start` (primera vez) como por `/reautorizar`
(reconexión).

### `handle_undo(chat_id)`
1. Requiere que el usuario ya exista (haya autorizado antes).
2. Obtiene un access token vigente vía `_get_valid_access_token`.
3. Si el registro del usuario no tiene `sheet_id` guardado (usuarios
   creados antes de la Fase 8), lo consulta con `get_sheet_id` y lo
   corrige con `update_sheet_id` — sin pedir reautorización.
4. Llama a `delete_last_row`. Si no había ningún gasto, avisa en vez de
   fallar.

### `handle_expense_message(chat_id, text)`
1. Requiere que el usuario ya exista.
2. Llama a `extraction.parser.extract_expense`. Si no se pudo interpretar
   el mensaje, pide reformular.
3. Obtiene un access token vigente vía `_get_valid_access_token`.
4. Escribe la fila en el Sheet con `append_expense_row` y confirma al
   usuario.

### `_get_valid_access_token(chat_id, user) -> str | None`
Función compartida por `handle_undo` y `handle_expense_message`: descifra
el refresh token guardado y lo cambia por un access token vigente. Si
falla (token expirado o revocado desde la cuenta de Google del usuario),
le avisa al usuario que use `/reautorizar` (nunca `/start`, para no
arriesgar la creación de un Sheet duplicado) y regresa `None`.

### `handle_oauth_callback(event)`
1. Lee `code` y `state` (= `chat_id`) de los query params.
2. Intercambia el código por tokens.
3. Si no viene `refresh_token`, pide reintentar `/start` o `/reautorizar`.
4. **Revisa si el usuario ya existía** (`get_user`):
   - Si ya existía y tenía `spreadsheet_id` → **no crea un Sheet nuevo**,
     solo actualiza el refresh token (`update_refresh_token`). Esto evita
     perder el histórico al reautorizar.
   - Si no existía → crea el Sheet (`create_expense_sheet`) y guarda todo
     el registro nuevo (`save_user`).
5. Confirma al usuario por Telegram y regresa una página HTML simple para
   el navegador.

## Variables de entorno usadas
`TELEGRAM_WEBHOOK_SECRET` directamente, y de forma indirecta (vía los
módulos que importa) todas las demás: `TELEGRAM_BOT_TOKEN`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`,
`ENCRYPTION_KEY`, `DYNAMODB_TABLE_NAME`, `LLM_FALLBACK_ENABLED`,
`LLM_API_KEY`, `LLM_MODEL`.
