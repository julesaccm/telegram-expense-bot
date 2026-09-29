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

Dentro de `handle_telegram_webhook`, un update de Telegram puede ser un
mensaje de texto normal o, desde la Fase F (botones inline), un
`callback_query` (tap de un botón) — este último se detecta con
`"callback_query" in body` y se enruta aparte, a
`handle_callback_query`, antes de llegar a la tabla de comandos de texto
de abajo.

## Comandos de Telegram reconocidos (dentro de `handle_telegram_webhook`)

| Comando/texto | Función | Qué hace |
| --- | --- | --- |
| `/start` | `handle_start` | Conecta la cuenta (primera vez). Si ya existe una cuenta conectada, **no** genera un link nuevo ni crea un Sheet — avisa y sugiere `/reautorizar`. |
| `/reautorizar` | `handle_reauth` | Genera el link de autorización de Google, sin importar si ya existía cuenta. Usado tanto para primera vez como para reconectar tras una revocación. |
| `/deshacer` | `handle_undo` | Borra el último gasto registrado. |
| `/categorias` | `handle_categorias` | Ver/administrar categorías personalizadas (Fase B, botones en Fase F5): listar, agregar, eliminar, renombrar. Autocorrige usuarios viejos sin `categories` guardado. |
| `/pago` | `handle_pago` | Ver o configurar el método de pago por default (Fase C3): `/pago` (ver actual), `/pago default efectivo\|tarjeta` (configurar). |
| `/corregir` | `handle_corregir` | Corrige la categoría o método de pago del **último** gasto (Fase C4): `/corregir categoria <nueva>`, `/corregir pago <efectivo\|tarjeta>`. Ajusta el aprendizaje al corregir categoría. |
| `/ayer <gasto>` | `handle_ayer` | Registra un gasto con la fecha de ayer (Fase D). |
| `/fecha DD/MM/AAAA <gasto>` | `handle_fecha` | Registra un gasto con una fecha específica (Fase D). Rechaza fechas futuras. |
| `/resumen semana\|mes\|año` | `handle_resumen` | Desglose de gastos por categoría y método de pago del periodo (Fase E). |
| `/cancelar` | `handle_cancelar` | Descarta un gasto pendiente (Fase C2/C3) **o** una acción de categorías a medias arrancada por botón (Fase F5) sin aplicar el cambio. |
| `/ayuda` | — (inline) | Envía `HELP_TEXT` con la lista de comandos. |
| *(cualquier otro texto)* | `_try_resolve_pending_category_action` → `handle_expense_message` | Primero se revisa si hay una acción de categorías a medias (Agregar/Renombrar arrancada por botón, Fase F5); si no, se interpreta como un gasto a registrar o como respuesta a una pregunta de categoría/pago pendiente (Fase C2/C3). |

Si llega uno de los comandos reconocidos de la tabla (excepto `/cancelar`,
que maneja su propio mensaje) mientras hay un gasto **o** una acción de
categorías pendiente, se cancela automáticamente (con aviso breve) antes
de ejecutar el comando — ver `_cancel_stale_pending`.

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
2. Si hay una pregunta pendiente vigente (categoría o método de pago,
   Fase C2/C3), este mensaje se trata como su respuesta — ver
   `_resolve_pending_step`. Si el pendiente ya expiró
   (> `PENDING_EXPENSE_TIMEOUT_MINUTES`), se descarta en silencio y se
   sigue como gasto nuevo.
3. Llama a `_process_expense_text` con `fecha=extraction.dates.fecha_hoy_iso()`
   (hora de México, no UTC).

### `handle_ayer(chat_id, text)` / `handle_fecha(chat_id, text)`
Comandos `/ayer <gasto>` y `/fecha DD/MM/AAAA <gasto>` (Fase D):
extraen el texto del gasto (y, en `/fecha`, parsean y validan la fecha
con `extraction.dates.parse_fecha_argumento`, rechazando fechas futuras
o mal formadas), y llaman a `_process_expense_text` con la fecha
correspondiente (`fecha_ayer_iso()` o la fecha parseada) en vez de la de
hoy.

### `_process_expense_text(chat_id, user, text, fecha)`
Núcleo compartido del registro de un gasto (Fase D, extraído de lo que
antes vivía directo en `handle_expense_message`), parametrizado por
`fecha` para poder reutilizarse en el flujo normal y en `/ayer`/`/fecha`:
1. Llama a `extraction.parser.extract_expense` **solo para el monto y la
   descripción** (la categorización ya no viene de ahí desde la Fase C).
   Si no se pudo interpretar el monto, pide reformular.
2. Llama a `extraction.classifier.classify` con las categorías del
   usuario (`_get_or_seed_categories`). Si no hay coincidencia, guarda un
   pendiente con `step="categoria"` **y la `fecha` recibida** (para no
   perderla si hace falta preguntar), y pregunta la categoría una sola
   vez — con un botón por categoría existente más "Otra" desde la Fase
   F4 (`telegram.keyboards.build_pendiente_categoria_menu`), además de
   seguir aceptando la respuesta por texto. Si hay coincidencia, pasa a
   `_resolve_payment_and_finish`.

### `_resolve_payment_and_finish(chat_id, user, amount, category, description, fecha)`
Resuelve el método de pago (Fase C3), con la misma filosofía de mínima
fricción que las categorías:
1. Si `extraction.payment.detect_payment_method` encuentra una mención
   explícita en el mensaje → se usa, sin preguntar.
2. Si no, pero el usuario ya tiene `default_payment_method` guardado →
   se usa ese, sin preguntar.
3. Si ninguna de las dos aplica → guarda un pendiente con
   `step="metodo_pago"` (conservando la categoría **y la fecha** ya
   resueltas) y pregunta una sola vez — con botones Efectivo/Tarjeta
   desde la Fase F4 (`telegram.keyboards.build_pendiente_pago_menu`),
   además de seguir aceptando la respuesta por texto. La respuesta se
   guarda como el nuevo default (`save_default_payment_method`).

### `_resolve_pending_step(chat_id, user, pending, answer)`
Reemplaza a `_resolve_pending_category` de la Fase C2 — ahora maneja
**dos** tipos de pregunta pendiente, distinguidos por `pending["step"]`.
Recupera `pending.get("fecha") or fecha_hoy_iso()` (compatibilidad hacia
atrás con pendientes de antes de la Fase D) y la propaga al siguiente
paso en ambos casos:
- `"categoria"`: busca si `answer` coincide con una categoría existente
  (si no, la crea con ese nombre), enseña las palabras clave del gasto
  original con `extraction.classifier.learn`, limpia el pendiente, y
  pasa a `_resolve_payment_and_finish` (puede generar una **segunda**
  pregunta, esta vez de método de pago, si tampoco hay default).
- `"metodo_pago"`: interpreta `answer` con
  `extraction.payment.normalize_payment_answer`; si no se reconoce, pide
  reformular sin perder el progreso. Si se reconoce, lo guarda como
  default, recupera la categoría ya resuelta (`pending["category"]`), y
  llama a `_finish_registering_expense`.

Un `pending_expense` sin `step` guardado (de antes de la Fase C3) se
trata como `"categoria"` por compatibilidad hacia atrás.

### `_finish_registering_expense(chat_id, user, amount, category, description, payment_method, fecha)`
Paso final compartido: obtiene un access token vigente, migra el
encabezado del Sheet a 5 columnas si hace falta (una sola vez por
usuario, ver `ensure_payment_method_column` / `mark_sheet_migrated`),
escribe la fila, y confirma al usuario. Usado tanto por el camino directo
(match inmediato de categoría y pago) como por los que pasaron por
alguna pregunta pendiente.

**Manejo especial de token inválido (Fase C4):** a diferencia de
`_get_valid_access_token` (usada en otros comandos), aquí el refresco de
token se maneja directamente dentro de la función — si falla, ya se
tiene categoría y método de pago completamente resueltos, así que en vez
de perderlos se guardan con `save_pending_retry` para reintento
automático (ver `_attempt_pending_retries`), y se le avisa al usuario
que no hace falta reescribir el gasto.

### `_pending_is_valid(pending) -> bool`
Compara `pending["created_at"]` contra
`PENDING_EXPENSE_TIMEOUT_MINUTES` (20 minutos) para decidir si el
pendiente sigue vigente o ya expiró. Aplica igual para ambos tipos de
pregunta (`step`).

### `_cancel_stale_pending(chat_id)`
Si hay una pregunta pendiente (de cualquier tipo), la descarta con un
aviso breve. Se llama antes de ejecutar cualquier comando reconocido
(excepto `/cancelar`), para que un pendiente viejo no interfiera con el
uso normal del bot.

### `handle_pago(chat_id, text)`
Comando `/pago` (Fase C3): sin argumentos, muestra el default actual (o
avisa que no hay ninguno); con `default efectivo|tarjeta`, lo configura
manualmente vía `save_default_payment_method`.

### `handle_corregir(chat_id, text)`
Comando `/corregir` (Fase C4, refactorizado en la Fase F3): parsea el
subcomando y delega en `_corregir_categoria` o `_corregir_pago` (ver
"Botones inline" más abajo) — la misma lógica que usan los botones de
Corregir, para no tener dos implementaciones que se puedan
desincronizar.

### `_get_valid_access_token(chat_id, user) -> str | None`
Función compartida por `handle_undo` y `handle_corregir`: descifra
el refresh token guardado y lo cambia por un access token vigente. Si
falla (token expirado o revocado desde la cuenta de Google del usuario),
le avisa al usuario que use `/reautorizar` (nunca `/start`, para no
arriesgar la creación de un Sheet duplicado) y regresa `None`. (No se
usa en `_finish_registering_expense` — ver nota de manejo especial
arriba.)

### `_attempt_pending_retries(chat_id, user, access_token)`
Fase C4: se llama desde `handle_oauth_callback` justo después de una
reautorización exitosa de un usuario existente. Reintenta **todos** los
gastos de `user["pending_retries"]` (si hay), reutilizando el
`access_token` recién obtenido del intercambio de código — no hace falta
refrescarlo de nuevo. Confirma los que se registraron con éxito; los que
vuelven a fallar se quedan guardados (`save_pending_retries`) para el
siguiente intento, en vez de perderse.

### `handle_oauth_callback(event)`
1. Lee `code` y `state` (= `chat_id`) de los query params.
2. Intercambia el código por tokens.
3. Si no viene `refresh_token`, pide reintentar `/start` o `/reautorizar`.
4. **Revisa si el usuario ya existía** (`get_user`):
   - Si ya existía y tenía `spreadsheet_id` → **no crea un Sheet nuevo**,
     solo actualiza el refresh token (`update_refresh_token`), confirma
     al usuario, y llama a `_attempt_pending_retries` (Fase C4) por si
     había algún gasto esperando esta reconexión.
   - Si no existía → crea el Sheet (`create_expense_sheet`), guarda todo
     el registro nuevo (`save_user`), y confirma al usuario.
5. Regresa una página HTML simple para el navegador.

## Botones inline (Fase F)

Ver `docs/fases/fase-20-botones-inline.md` para el contexto completo y
`docs/modulos/telegram-keyboards.md` para la convención de
`callback_data`. Resumen de las funciones de despacho, todas en
`handler.py`:

### `handle_callback_query(callback_query: dict)`
Punto de entrada para cualquier tap de botón. Responde el
`callback_query` de inmediato (`answer_callback_query`, obligatorio para
que Telegram no deje el botón "cargando"), y delega en
`_dispatch_callback`. Nunca deja pasar una excepción sin avisarle al
usuario.

### `_dispatch_callback(chat_id, message_id, data)`
Parte `data` por `:` y enruta según el primer segmento (`menu`,
`resumen`, `pago`, `corregir`, `pendiente`) a la función `_dispatch_*`
correspondiente.

### `_dispatch_menu` / `_dispatch_resumen` / `_dispatch_pago` / `_dispatch_corregir`
Botones del menú principal y sus submenús (Fase F2/F3). Cada uno valida
que el usuario ya esté conectado (mismo mensaje que su comando de texto
si no), y para las acciones que ya llegan resueltas (Deshacer,
Reautorizar, Ayuda, y toda hoja de un submenú) llama a la misma función
que usa el comando de texto — nunca hay una segunda implementación.
`corregir:categoria` reutiliza `_corregir_categoria`; `corregir:pago`
reutiliza `_corregir_pago` (ver abajo).

### `_dispatch_pendiente(chat_id, message_id, resto)`
Botones de una pregunta pendiente (categoría o método de pago de un
gasto en proceso, Fase F4). Verifica que el pendiente exista, no haya
expirado (`_pending_is_valid`), y que su `step` actual coincida con el
tipo de botón tocado (para no aceptar un botón "atrasado" de un paso que
el pendiente ya superó). Si todo cuadra, llama a `_resolve_pending_step`
con la respuesta ya resuelta (nombre de categoría, o `"efectivo"` /
`"tarjeta"`) — la misma función que procesa la respuesta escrita.

### `_quitar_teclado_de_pregunta(chat_id, pending)`
Corrección posterior a la Fase F4: sin esto, el teclado de "¿qué
categoría?" / "¿efectivo o tarjeta?" se quedaba visible en el chat aunque
ya se hubiera respondido. Se llama desde `_resolve_pending_step`, justo
después de que una respuesta se resuelve con éxito (no si se vuelve a
preguntar por una respuesta inválida), y le quita el teclado
(`telegram.bot.edit_message_reply_markup` +
`telegram.keyboards.remove_keyboard`) al mensaje de la pregunta —
identificado por `pending["question_message_id"]`, guardado al mandar la
pregunta (ver `save_pending_expense` en
`docs/modulos/storage-dynamo_client.md`) — convertido explícitamente con
`int(...)` porque DynamoDB lo regresa como `Decimal`, y un `Decimal` en
el payload tira un `TypeError` al armar el JSON antes de llegar siquiera
a la llamada de red (bug real encontrado en producción, ver
`docs/fases/fase-20-botones-inline.md`). Como vive dentro de
`_resolve_pending_step`, cubre **los dos** caminos de respuesta (botón y
texto) con una sola llamada — no hace falta nada aparte en
`_dispatch_pendiente`. Si el pendiente es de antes de este campo
(`question_message_id` ausente) o si `send_message` falló al mandar la
pregunta, simplemente no hay nada que quitar y no pasa nada.

### `_dispatch_categorias(chat_id, message_id, resto)`
Submenú de `/categorias` (Fase F5). `categorias:eliminar(:idx:<i>)` queda
100% resuelto por botón: valida que no sea la única categoría restante,
borra y confirma. `categorias:agregar` y `categorias:renombrar(:idx:<i>)`
no pueden evitar pedir un nombre nuevo por texto (todavía no existe) —
solo llaman a `_iniciar_pending_category_action` y avisan qué escribir;
el nombre en sí llega como un mensaje de texto normal, atrapado por
`_try_resolve_pending_category_action` (ver abajo) antes de llegar a
`handle_expense_message`.

### `_iniciar_pending_category_action(chat_id, tipo, vieja=None)` / `_try_resolve_pending_category_action(chat_id, text) -> bool`
Par de funciones de la Fase F5 que implementan el único caso donde un
botón necesita una respuesta de texto libre: la primera guarda el
pendiente (`storage.dynamo_client.save_pending_category_action`); la
segunda se llama en `handle_telegram_webhook` **antes** de
`handle_expense_message` para cualquier texto que no sea un comando
reconocido — si hay un pendiente vigente (no expirado, mismo timeout que
`pending_expense`), interpreta el texto como el nombre nuevo y regresa
`True` (el mensaje ya se consumió); si no hay nada pendiente, regresa
`False` y el texto sigue su camino normal como un gasto a registrar.

### `_volver_al_menu_principal(chat_id, message_id)`
Redibuja (`edit_message_text`) el mensaje del menú de vuelta al estado
inicial tras ejecutar una hoja de un submenú, para que quede listo para
el siguiente tap.

### `_prepare_correction(chat_id, user) -> (access_token, (row_number, row_values)) | None`
Extraído de `handle_corregir` en la Fase F3 para compartirlo con los
botones: trae un access token vigente y la última fila del Sheet. Si
algo falla, ya le avisó al usuario y regresa `None`.

### `_corregir_categoria(chat_id, user, nueva_categoria_input)` / `_corregir_pago(chat_id, user, method)`
Núcleo de `/corregir categoria` y `/corregir pago` (extraído de
`handle_corregir` en la Fase F3). `handle_corregir` (texto) y
`_dispatch_corregir` (botón) llaman a estas mismas dos funciones.


`TELEGRAM_WEBHOOK_SECRET` directamente, y de forma indirecta (vía los
módulos que importa) todas las demás: `TELEGRAM_BOT_TOKEN`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`,
`ENCRYPTION_KEY`, `DYNAMODB_TABLE_NAME`, `LLM_FALLBACK_ENABLED`,
`LLM_API_KEY`, `LLM_MODEL`.
