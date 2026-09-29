# Fase F — Botones inline (Telegram) en vez de comandos de texto

## Objetivo
El bot funcionaba 100% por comandos de texto (`/resumen mes`, `/corregir
categoria Comida`, etc.). Esta fase agrega **botones inline de Telegram**
como forma alterna de usar casi todo el bot, sin quitar los comandos de
texto — ambos caminos conviven y llaman a la misma lógica interna, nunca
hay dos implementaciones de una misma acción.

Se dividió en 6 subfases, cada una un entregable probado por separado
(F5 se implementó al final, después de F6, por decisión explícita
durante el desarrollo):

| Subfase | Qué agrega |
| --- | --- |
| F1 — Infraestructura | Enviar/editar teclados inline y recibir taps (`callback_query`). Sin cambios visibles todavía. |
| F2 — Menú principal | `/start` y `/ayuda` muestran un menú de botones. Deshacer, Reautorizar y Ayuda ya quedan 100% funcionales por botón. |
| F3 — Submenús | Resumen (Semana/Mes/Año), Pago (Efectivo/Tarjeta) y Corregir (Categoría/Pago) quedan resueltos por botón. |
| F4 — Preguntas pendientes | Las preguntas que el bot hace al registrar un gasto (¿qué categoría? / ¿efectivo o tarjeta?) también traen botones. |
| F6 — Menú persistente + limpieza | Comandos registrados ante Telegram (`setMyCommands`) para el botón de menú nativo; `/ayuda` menciona los botones. |
| F5 — Gestión de categorías | Agregar/Eliminar/Renombrar categorías por botón (Eliminar 100% resuelto; Agregar/Renombrar arrancan por botón y piden el nombre por texto). |

Nota de orden: la Fase F5 se implementó al final a propósito (después de
F6), por decisión explícita durante el desarrollo.

## F1 — Infraestructura

Telegram manda un tap de botón como un update de tipo `callback_query`,
con una forma distinta a la de un mensaje normal (trae `callback_query_id`
y el chat va anidado en `.message.chat`), así que se enruta aparte desde
`handle_telegram_webhook`.

- **`telegram/bot.py`**: `send_message` ahora acepta `reply_markup`
  opcional (sin romper las llamadas existentes, que no lo mandan).
  Funciones nuevas: `edit_message_text`, `edit_message_reply_markup`
  (para navegar un menú editando el mismo mensaje, sin llenar el chat) y
  `answer_callback_query` (obligatorio llamarlo en cuanto llega un tap, o
  Telegram deja el botón con el reloj de "cargando" en el cliente del
  usuario).
- **`telegram/keyboards.py`** (nuevo): `inline_keyboard(rows)` — helper
  que convierte una lista de filas `[(texto, callback_data), ...]` al
  formato que espera la API de Telegram.
- **`handler.py`**: `handle_telegram_webhook` detecta `"callback_query"
  in body` y lo manda a `handle_callback_query` en vez de al flujo normal
  de mensajes.

## F2 — Menú principal

`telegram/keyboards.build_main_menu()` arma el teclado con 7 botones:
Resumen, Categorías, Método de pago, Corregir último, Deshacer último,
Reautorizar, Ayuda. Se adjunta a `/ayuda`, al `/start` de un usuario ya
conectado, y a los mensajes de confirmación tras conectar Google
(`handle_oauth_callback`).

El despacho vive en `handler.py`, namespace `"menu:"` del
`callback_data`:
- **Ya resueltas sin submenú** (`_MENU_ACCIONES_LISTAS`): Deshacer,
  Reautorizar, Ayuda — llaman directo a `handle_undo` / `handle_reauth` /
  el mismo texto de `/ayuda`. No hay una segunda implementación.
- **Con submenú propio** (F3): Resumen, Pago, Corregir.
- **Todavía sin submenú** (`_MENU_ACCIONES_PENDIENTES`, pendiente para
  una fase futura de gestión de categorías): Categorías — el botón le
  recuerda al usuario el comando de texto equivalente en vez de fingir
  una función que no existe.

## F3 — Submenús de Resumen, Pago y Corregir

Los botones de primer nivel (`menu:resumen`, `menu:pago`,
`menu:corregir`) **editan el mismo mensaje** (`edit_message_text`) para
mostrar su submenú, en vez de mandar uno nuevo — así el chat no se llena
de mensajes de navegación. Cada hoja del árbol ejecuta la acción y
regresa al menú principal editando otra vez el mismo mensaje
(`_volver_al_menu_principal`).

- **Resumen** (`resumen:semana|mes|anio`) → llama a `handle_resumen` con
  el periodo, igual que el comando de texto.
- **Pago** (`pago:efectivo|tarjeta`) → llama a
  `storage.dynamo_client.save_default_payment_method` directo y confirma.
  El submenú muestra el default actual antes de preguntar a cuál
  cambiarlo.
- **Corregir**:
  - `corregir:pago:efectivo|tarjeta` — corrige el método de pago del
    último gasto.
  - `corregir:categoria` → lista **las categorías existentes del
    usuario** como botones (`corregir:categoria:idx:<i>`, referenciadas
    por índice y no por nombre, para no toparse con el límite de 64
    bytes de Telegram ni con caracteres especiales) más un botón
    "✏️ Otra (escribir)" para cuando la categoría correcta todavía no
    existe — ahí sí hace falta escribir el nombre, no se puede evitar.

### Refactor de `/corregir` (texto)
Para que el botón y el comando de texto compartan una sola
implementación, `handle_corregir` se partió en:
- `_prepare_correction(chat_id, user)` — trae un access token vigente y
  la última fila del Sheet; si algo falla, ya avisó al usuario y regresa
  `None`.
- `_corregir_categoria(chat_id, user, nueva_categoria)` — ajusta el
  aprendizaje (`unlearn`/`learn`) y sobreescribe la fila.
- `_corregir_pago(chat_id, user, method)` — sobreescribe solo la columna
  de método de pago.

`handle_corregir` (texto) y `_dispatch_corregir` (botones) llaman a las
mismas dos funciones — nunca hay dos caminos que se puedan desincronizar.

## F4 — Botones en las preguntas pendientes

Las dos preguntas que el bot hace al registrar un gasto ahora traen
botones, además de seguir aceptando texto libre (algunos usuarios
prefieren escribir directo, y sigue funcionando exactamente igual que
antes):

- **¿Qué categoría es este gasto?** (`_process_expense_text`) — un botón
  por cada categoría existente del usuario
  (`telegram.keyboards.build_pendiente_categoria_menu`, mismo esquema por
  índice que en Corregir) más "✏️ Otra (escribir abajo)".
- **¿Efectivo o tarjeta?** (`_resolve_payment_and_finish`) — botones
  `pendiente:pago:efectivo` / `pendiente:pago:tarjeta`
  (`build_pendiente_pago_menu`).

El despacho (`_dispatch_pendiente` en `handler.py`) reutiliza
**exactamente** `_resolve_pending_step` — la misma función que procesa la
respuesta cuando el usuario la escribe — pasándole el nombre de la
categoría o `"efectivo"`/`"tarjeta"` como si fuera la respuesta de texto.

### Casos borde cubiertos
- **Botón sin pendiente activo** (ya se resolvió, se canceló, o nunca
  existió) → avisa en vez de fallar.
- **Pendiente expirado** (> `PENDING_EXPENSE_TIMEOUT_MINUTES`, 20 min) →
  mismo aviso, no revive un pendiente viejo.
- **Botón "atrasado"** — el usuario tenía el mensaje de la pregunta de
  categoría abierto, pero mientras tanto ya la respondió por texto (o por
  otro botón) y el pendiente avanzó a `step="metodo_pago"`; tocar el
  botón viejo de categoría no reescribe nada — se compara
  `pending["step"]` contra el tipo de botón antes de actuar.

## F6 — Menú persistente de Telegram + limpieza

- **`scripts/set_bot_commands.py`** (nuevo): registra ante Telegram
  (`setMyCommands`) la lista de comandos con su descripción — esto es lo
  que hace aparecer el botón de menú nativo (el ícono redondo junto al
  campo de texto) y el autocompletado al escribir "/". Es una
  configuración de una sola vez, como `setWebhook`
  (`docs/fases/fase-03-webhook.md`), **no** corre en la Lambda. Sin
  dependencias externas (solo `urllib`, igual que `telegram/bot.py`).
  Documentado en `docs/comandos.md`.
- **`HELP_TEXT`** (`src/handler.py`): una línea nueva ("También puedes
  tocar los botones de abajo 👇...") para que quien llega por `/ayuda` o
  por el botón "❓ Ayuda" del menú sepa que existen ambos caminos.
- **Limpieza**: se revisó `handler.py` en busca de comentarios `TODO`
  sueltos de fases anteriores del trabajo de botones — no quedaba
  ninguno (el único `TODO` de F1 se resolvió al implementar el despacho
  real en F2).

### Nota sobre el "menú persistente"
El botón de menú nativo de Telegram (el que aparece junto al campo de
texto cuando hay comandos registrados) es **complementario** al menú de
botones inline de las Fases F2–F4, no lo reemplaza: uno vive en la barra
de mensajes (siempre visible, pero solo lista comandos, sin submenús ni
botones de opciones fijas), el otro vive dentro de un mensaje del chat
(aparece con `/start`/`/ayuda`, y sí soporta la navegación con submenús
que se construyó en F3/F4). Se mantienen los dos porque cada uno resuelve
un momento distinto: el nativo es el atajo rápido para alguien que ya
sabe qué comando quiere escribir; el inline es la experiencia guiada para
quien prefiere no escribir nada.

## F5 — Gestión de categorías por botón

Botón "📂 Categorías" del menú principal → ya no manda el texto interino
de las Fases 2–4, abre el submenú real (`build_categorias_menu`): Agregar
/ Renombrar / Eliminar.

- **Eliminar** (`categorias:eliminar` → `categorias:eliminar:idx:<i>`)
  queda **100% resuelto por botón**: lista las categorías existentes
  (por índice, mismo esquema que Corregir/Preguntas pendientes), tocar
  una la elimina de inmediato — respetando la misma regla que el comando
  de texto (no se puede eliminar la única categoría restante).
- **Agregar** (`categorias:agregar`) y **Renombrar**
  (`categorias:renombrar` → `categorias:renombrar:idx:<i>`) no pueden
  evitar pedir un nombre nuevo por texto — el nombre todavía no existe,
  no hay nada que listar como botón. El botón solo **arranca** ese flujo:
  guarda un `pending_category_action` (nuevo campo en Dynamo, análogo a
  `pending_expense` pero para esto) con `type="agregar"` o
  `type="renombrar"` (+ `vieja` en este segundo caso), y le dice al
  usuario qué escribir. El siguiente mensaje de texto se intercepta
  **antes** de `handle_expense_message`
  (`_try_resolve_pending_category_action` en
  `handle_telegram_webhook`) y se interpreta como la respuesta, no como
  un gasto nuevo.
- Mismo criterio de expiración que `pending_expense`
  (`PENDING_EXPENSE_TIMEOUT_MINUTES`, 20 min): un pendiente de categorías
  viejo no revive, el siguiente texto se trata normal.
- `/cancelar` y "llega otro comando reconocido mientras hay un pendiente"
  (`_cancel_stale_pending`) ahora también cancelan una acción de
  categorías a medias, con el mismo patrón que ya usaban para un gasto a
  medias.

### Refactor de `/categorias` (texto)
`_send_categories_list` ahora arma el texto con un helper compartido
(`_formato_lista_categorias`) que también usa el submenú de botones — un
solo lugar que decide cómo se ve la lista de categorías, sin importar si
se llegó por `/categorias` o tocando el botón del menú.

## Corrección posterior a F4: quitar el teclado al responder

Reportado tras probar el bot en producción: el mensaje "¿qué categoría
es este gasto?" / "¿efectivo o tarjeta?" se quedaba con el teclado de
botones visible en el chat aunque el usuario ya hubiera respondido (por
botón o escribiendo). Causa: `handler.py` nunca guardaba el `message_id`
de esa pregunta, así que no había forma de editarla después.

Cambios:
- **`telegram/bot.py`**: `send_message` ahora regresa el `message_id`
  del mensaje enviado (antes regresaba el código de estado HTTP, que
  nadie usaba). `edit_message_text`, `edit_message_reply_markup` y
  `answer_callback_query` ahora regresan `bool` (si Telegram confirmó el
  cambio), por la misma razón: se cambió `_post` para parsear y regresar
  el cuerpo de la respuesta en vez de solo el status code.
- **`telegram/keyboards.py`**: `remove_keyboard()` — un `reply_markup`
  con `inline_keyboard` vacío, la forma en que Telegram espera "quita el
  teclado de aquí" (pasar `None` a `edit_message_reply_markup` no lo
  hace, solo omite el campo).
- **`storage/dynamo_client.py`**: `save_pending_expense` acepta ahora
  `question_message_id` opcional, guardado dentro de `pending_expense`.
- **`handler.py`**: `_process_expense_text` y `_resolve_payment_and_finish`
  capturan el `message_id` que regresa `send_message` al mandar cada
  pregunta, y lo pasan a `save_pending_expense`. `_resolve_pending_step`
  llama a la función nueva `_quitar_teclado_de_pregunta` justo después de
  resolver con éxito cualquiera de los dos pasos (categoría o método de
  pago) — cubre botón y texto con una sola implementación, porque los dos
  caminos terminan en `_resolve_pending_step`.

Casos cubiertos por las pruebas nuevas (`tests/test_botones_pendientes.py`):
responder por texto quita el teclado; responder por botón quita el
teclado; si hay dos preguntas seguidas (categoría → pago, cuando no hay
default), cada una quita el teclado de **su propio** mensaje, no el
mismo dos veces; si la respuesta no es válida y el bot vuelve a
preguntar, el teclado original se queda intacto (todavía no se respondió
de verdad).

### Bug real encontrado al probar en producción: `Decimal` no es serializable a JSON

Con el cambio anterior ya desplegado, el teclado seguía sin quitarse.
Causa raíz: DynamoDB regresa **cualquier** número como `Decimal`, no
`int` — así que `pending["question_message_id"]`, leído de vuelta de
Dynamo dentro de `_resolve_pending_step`, llegaba como `Decimal`. El
`json.dumps` dentro de `telegram.bot._post` truena con `Decimal` (no es
serializable a JSON por default), **antes** de siquiera intentar la
llamada de red — y esa excepción quedaba atrapada en silencio por el
`try/except` de `_quitar_teclado_de_pregunta`, así que el gasto se
registraba bien pero el teclado nunca se quitaba, sin ningún error
visible para el usuario (solo un log en CloudWatch).

Las pruebas de la corrección anterior no lo atraparon porque mockean
`handler.edit_message_reply_markup` por completo — nunca llegan a
ejecutar el `json.dumps` real.

**Corrección, en dos niveles:**
- `handler._quitar_teclado_de_pregunta` — convierte explícitamente con
  `int(message_id)` antes de pasarlo a `edit_message_reply_markup` (mismo
  patrón que ya se usaba para `amount` en `_resolve_pending_step`).
- `telegram/bot.py` — defensa adicional a nivel de transporte: `_post`
  ahora llama a `json.dumps(payload, default=_json_default)`, donde
  `_json_default` convierte cualquier `Decimal` que se cuele (de aquí o
  de donde sea, a futuro) a `int` o `float` en vez de tronar.

**Prueba de regresión nueva** (`tests/test_telegram_bot_serializacion.py`):
a propósito, **no** mockea `telegram.bot` — solo mockea
`urllib.request.urlopen`, para que la serialización JSON real sí se
ejecute. Verificada manualmente contra el código sin el fix: sin él, dos
de las tres pruebas fallan con exactamente el `TypeError` de arriba.

## Archivos nuevos
- `src/telegram/keyboards.py`
- `tests/test_callback_query_routing.py` (F1)
- `tests/test_menu_principal.py` (F2)
- `tests/test_submenus_fase3.py` (F3)
- `tests/test_botones_pendientes.py` (F4)
- `scripts/set_bot_commands.py` (F6)
- `tests/test_categorias_botones.py` (F5)

## Archivos modificados
- `src/telegram/bot.py` — `reply_markup`, `edit_message_text`,
  `edit_message_reply_markup`, `answer_callback_query`.
- `src/handler.py` — enrutamiento de `callback_query`, despacho de menús
  y submenús, botones en las preguntas pendientes, refactor de
  `/corregir`.

## Efecto secundario detectado y corregido: mocks de prueba
Al agregar `reply_markup` a `send_message` en varios puntos (F2), se
rompió la firma que usaban los mocks de `send_message` en 5 archivos de
prueba ya existentes (`lambda chat_id, text: ...`, sin aceptar
`reply_markup`). Estaba tapado porque esos archivos ya fallaban por
completo por falta del modelo de spaCy (`es_core_news_sm`) en el entorno
de pruebas — al instalarlo, salió a la luz un test real roto
(`test_reautorizar_sin_pendientes_no_manda_mensaje_extra`). Se corrigió
la firma del mock en los 5 archivos (`tests/test_pending_expense_flow.py`,
`tests/test_payment_flow.py`, `tests/test_correction_and_retry.py`,
`tests/test_dates_flow.py`, `tests/test_resumen_flow.py`) para aceptar
`reply_markup=None`.

## Pruebas
158 pruebas en total pasan (suite completa, incluyendo las que dependen
de spaCy). Desglose de lo nuevo del trabajo de botones: F1 (4), F2 (10),
F3 (12), F4 (8), F5 (13), corrección post-F4 (4), bug real de `Decimal`
(3) — 54 pruebas nuevas en total. F6 no agregó pruebas propias (es
configuración externa vía `scripts/set_bot_commands.py`, sin lógica
nueva en `handler.py` más allá de la línea añadida a `HELP_TEXT`, ya
cubierta por las pruebas existentes de `/ayuda`).

## Pendiente
Con F1–F6 completas, no queda ninguna subfase planeada pendiente del
trabajo de botones inline. Ideas para una fase futura, no comprometidas:
- Un botón de menú/regreso dentro del submenú de "Otra (escribir)" de
  categoría (Fase F4) para cancelar sin tener que escribir `/cancelar`.
- Confirmación con botones "¿Seguro?" antes de eliminar una categoría con
  muchas palabras clave aprendidas.
