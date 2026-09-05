# `src/handler.py`

Punto de entrada de la función Lambda (configurado como
`handler.lambda_handler`). Recibe **todas** las solicitudes que llegan a la
Function URL y las enruta según método HTTP y path.

## Rutas

| Método | Path | Función |
| --- | --- | --- |
| `POST` | `/` | Webhook de Telegram → `handle_telegram_webhook` |
| `GET` | `/oauth/callback` | Callback de OAuth de Google → `handle_oauth_callback` |

## `lambda_handler(event, context)`
Lee `event["requestContext"]["http"]["method"]` y `event["rawPath"]` para
decidir a qué función delegar.

## `handle_telegram_webhook(event)`
1. Valida el header `X-Telegram-Bot-Api-Secret-Token` contra
   `TELEGRAM_WEBHOOK_SECRET`. Si no coincide → `403`.
2. Parsea el `body` (update de Telegram) y extrae `chat_id` y `text`.
3. Si `text == "/start"` → genera el link de autorización
   (`google_oauth.build_auth_url`) y lo manda al usuario.
4. En cualquier otro caso → responde con un echo temporal (placeholder
   hasta que se implemente el motor de extracción en la Fase 6).

## `handle_oauth_callback(event)`
1. Lee `code` y `state` (= `chat_id`) de los query params.
2. Intercambia el código por tokens (`google_oauth.exchange_code`).
3. Si no viene `refresh_token` (puede pasar si el usuario ya había
   autorizado antes sin `prompt=consent`), pide reintentar `/start`.
4. Crea el Sheet del usuario (`sheets_client.create_expense_sheet`).
5. Cifra el refresh token (`encryption.encrypt`) y lo guarda junto con el
   `spreadsheet_id` en DynamoDB (`storage.dynamo_client.save_user`).
6. Confirma al usuario por Telegram y regresa una página HTML simple para
   el navegador.

## Variables de entorno usadas
`TELEGRAM_WEBHOOK_SECRET` (indirectamente, vía los módulos que importa:
`TELEGRAM_BOT_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
`GOOGLE_REDIRECT_URI`, `ENCRYPTION_KEY`, `DYNAMODB_TABLE_NAME`).
