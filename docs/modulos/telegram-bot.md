# `src/telegram/bot.py`

Envío de mensajes al usuario vía la API de Telegram. Se separó del
`handler.py` original en la Fase 5 para reutilizarlo tanto en el webhook
como en el callback de OAuth. Desde la Fase F (botones inline) también
concentra las llamadas para adjuntar/editar teclados y responder taps de
botones.

## Funciones

### `send_message(chat_id, text: str, reply_markup: dict | None = None) -> int | None`
Llama al endpoint `sendMessage` de la API de Telegram
(`https://api.telegram.org/bot<TOKEN>/sendMessage`). Regresa el código de
estado HTTP, o `None` si hubo un error de red (que se registra con
`print` para verse en CloudWatch Logs). `reply_markup` es opcional (Fase
F) y se usa para adjuntar un teclado inline construido con
`telegram.keyboards`; si se omite, el comportamiento es idéntico al de
antes de la Fase F.

### `edit_message_text(chat_id, message_id, text: str, reply_markup: dict | None = None) -> int | None`
Fase F. Edita el texto (y opcionalmente el teclado) de un mensaje ya
enviado, vía `editMessageText`. Se usa para navegar entre menús y
submenús sin llenar el chat de mensajes nuevos (ver `_dispatch_menu` /
`_volver_al_menu_principal` en `handler.py`).

### `edit_message_reply_markup(chat_id, message_id, reply_markup: dict | None) -> int | None`
Fase F. Cambia solo el teclado de un mensaje ya enviado, sin tocar su
texto, vía `editMessageReplyMarkup`.

### `answer_callback_query(callback_query_id, text: str | None = None, show_alert: bool = False) -> int | None`
Fase F. Responde a un `callback_query` (tap de un botón inline), vía
`answerCallbackQuery`. Es obligatorio llamarlo en cuanto llega uno,
aunque sea sin texto: si no se llama, Telegram deja el botón mostrando el
reloj de "cargando" en el cliente del usuario hasta que expira solo.

## Variables de entorno usadas
`TELEGRAM_BOT_TOKEN`.

## Dependencias
Ninguna externa — solo `json` y `urllib.request`.
