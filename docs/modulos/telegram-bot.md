# `src/telegram/bot.py`

Envío de mensajes al usuario vía la API de Telegram. Se separó del
`handler.py` original en la Fase 5 para reutilizarlo tanto en el webhook
como en el callback de OAuth.

## Funciones

### `send_message(chat_id, text: str) -> int | None`
Llama al endpoint `sendMessage` de la API de Telegram
(`https://api.telegram.org/bot<TOKEN>/sendMessage`). Regresa el código de
estado HTTP, o `None` si hubo un error de red (que se registra con
`print` para verse en CloudWatch Logs).

## Variables de entorno usadas
`TELEGRAM_BOT_TOKEN`.

## Dependencias
Ninguna externa — solo `json` y `urllib.request`.
