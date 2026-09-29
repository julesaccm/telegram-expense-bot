# `src/telegram/bot.py`

Envío de mensajes al usuario vía la API de Telegram. Se separó del
`handler.py` original en la Fase 5 para reutilizarlo tanto en el webhook
como en el callback de OAuth. Desde la Fase F (botones inline) también
concentra las llamadas para adjuntar/editar teclados y responder taps de
botones.

## Funciones

### `_json_default(obj)`
`default=` de `json.dumps` (uso interno de `_post`). Convierte `Decimal`
—lo que DynamoDB regresa para cualquier número, y que `json.dumps` no
sabe serializar por sí solo— a `int` (si es un entero exacto, como
cualquier ID de Telegram) o `float`. Se agregó tras un bug real: un
`message_id` guardado en `pending_expense` llegaba como `Decimal` al
leerlo de vuelta, y sin esto la llamada a Telegram truena en silencio
*antes* de intentar la red (ver
`docs/fases/fase-20-botones-inline.md`, sección "Bug real encontrado al
probar en producción").

### `send_message(chat_id, text: str, reply_markup: dict | None = None) -> int | None`
Llama al endpoint `sendMessage` de la API de Telegram. Regresa el
`message_id` del mensaje enviado, o `None` si hubo un error — el
`message_id` es lo que permite editar ese mensaje después (por ejemplo,
para quitarle el teclado inline en cuanto el usuario ya respondió, ver
`edit_message_reply_markup` y `handler._quitar_teclado_de_pregunta`,
corrección posterior a la Fase F4). `reply_markup` es opcional y se usa
para adjuntar un teclado inline construido con `telegram.keyboards`; si
se omite, el comportamiento es idéntico al de antes de la Fase F.

### `edit_message_text(chat_id, message_id, text: str, reply_markup: dict | None = None) -> bool`
Fase F. Edita el texto (y opcionalmente el teclado) de un mensaje ya
enviado, vía `editMessageText`. Se usa para navegar entre menús y
submenús sin llenar el chat de mensajes nuevos (ver `_dispatch_menu` /
`_volver_al_menu_principal` en `handler.py`). Regresa `True` si Telegram
confirmó el cambio.

### `edit_message_reply_markup(chat_id, message_id, reply_markup: dict | None) -> bool`
Fase F. Cambia solo el teclado de un mensaje ya enviado, sin tocar su
texto, vía `editMessageReplyMarkup`. Para **quitar** un teclado por
completo, pasa `telegram.keyboards.remove_keyboard()` — pasar `None` aquí
simplemente no incluye el campo en la llamada a Telegram, y el teclado
viejo se queda como estaba (no lo borra). Regresa `True` si Telegram
confirmó el cambio.

### `answer_callback_query(callback_query_id, text: str | None = None, show_alert: bool = False) -> bool`
Fase F. Responde a un `callback_query` (tap de un botón inline), vía
`answerCallbackQuery`. Es obligatorio llamarlo en cuanto llega uno,
aunque sea sin texto: si no se llama, Telegram deja el botón mostrando el
reloj de "cargando" en el cliente del usuario hasta que expira solo.

## Variables de entorno usadas
`TELEGRAM_BOT_TOKEN`.

## Dependencias
Ninguna externa — solo `json` y `urllib.request`.
