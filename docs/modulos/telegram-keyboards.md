# `src/telegram/keyboards.py`

Construcción de teclados inline de Telegram. Nuevo en la Fase F (botones
inline) — ver `docs/fases/fase-20-botones-inline.md` para el contexto
completo de por qué existe y cómo se despachan los taps en `handler.py`.

## Convención de `callback_data`

Los botones de este módulo usan un `callback_data` con segmentos
separados por `:`, que `handler._dispatch_callback` parte y enruta:

- `menu:<accion>` — primer nivel del menú principal (`resumen`, `pago`,
  `corregir`, `categorias`, `deshacer`, `reautorizar`, `ayuda`, `volver`).
- `resumen:<semana|mes|anio>` — hoja del submenú de Resumen.
- `pago:<efectivo|tarjeta>` — hoja del submenú de Pago.
- `corregir:categoria` / `corregir:categoria:otra` /
  `corregir:categoria:idx:<i>` / `corregir:pago` /
  `corregir:pago:<efectivo|tarjeta>` — submenú de Corregir.
- `pendiente:categoria:idx:<i>` / `pendiente:categoria:otra` /
  `pendiente:pago:<efectivo|tarjeta>` — respuesta a una pregunta pendiente
  (categoría o método de pago de un gasto que se está registrando).
- `categorias:eliminar` / `categorias:eliminar:idx:<i>` /
  `categorias:agregar` / `categorias:renombrar` /
  `categorias:renombrar:idx:<i>` — submenú de gestión de categorías.

Las categorías se referencian **por índice** (`idx:<i>`, contra
`list(categories.keys())` en el momento del tap) y no por nombre, para no
toparse con el límite de 64 bytes que Telegram impone a `callback_data`
ni con caracteres especiales (acentos, emojis) en el nombre.

## Funciones

### `inline_keyboard(rows: list[list[tuple[str, str]]]) -> dict`
Helper genérico: convierte una lista de filas de botones
`(texto_visible, callback_data)` al formato `reply_markup` que espera la
API de Telegram (`{"inline_keyboard": [[{"text": ..., "callback_data":
...}, ...], ...]}`). Todas las demás funciones de este módulo son azúcar
sintáctica sobre esta.

### `remove_keyboard() -> dict`
Corrección posterior a la Fase F4. `reply_markup` para quitarle el
teclado inline a un mensaje ya enviado, vía
`telegram.bot.edit_message_reply_markup`. Un `inline_keyboard` vacío es
la forma en que la API de Telegram espera "ya no muestres ningún botón
aquí" — pasar `None` a `edit_message_reply_markup` no sirve para esto.
Usado por `handler._quitar_teclado_de_pregunta` para que el menú de la
pregunta pendiente (categoría o método de pago) no se quede "vivo" en el
chat una vez que el usuario ya respondió, por botón o por texto.

### `build_main_menu() -> dict`
Menú principal (Fase F2): 7 botones — Resumen, Categorías, Método de
pago, Corregir último, Deshacer último, Reautorizar, Ayuda.

### `build_resumen_menu() -> dict`
Submenú de `/resumen` (Fase F3): Semana / Mes / Año + "⬅️ Menú".

### `build_pago_menu() -> dict`
Submenú de `/pago` (Fase F3): Efectivo / Tarjeta + "⬅️ Menú".

### `build_corregir_menu() -> dict`
Submenú de `/corregir` (Fase F3): elegir entre Categoría o Método de pago
+ "⬅️ Menú".

### `build_corregir_pago_menu() -> dict`
Hoja de "Corregir → Método de pago" (Fase F3): Efectivo / Tarjeta +
"⬅️ Menú".

### `build_corregir_categoria_menu(category_names: list[str]) -> dict`
Hoja de "Corregir → Categoría" (Fase F3): un botón por cada categoría
existente del usuario, más "✏️ Otra (escribir)" para una categoría nueva,
más "⬅️ Menú".

### `build_pendiente_categoria_menu(category_names: list[str]) -> dict`
Pregunta pendiente "¿qué categoría es este gasto?" (Fase F4). Mismo
esquema que `build_corregir_categoria_menu`, pero **sin** botón "Volver"
— no es un submenú de navegación, es una pregunta puntual sobre un gasto
que se está registrando.

### `build_pendiente_pago_menu() -> dict`
Pregunta pendiente "¿efectivo o tarjeta?" (Fase F4): Efectivo / Tarjeta,
sin botón "Volver" (mismo motivo que arriba).

### `build_categorias_menu() -> dict`
Submenú de `/categorias` (Fase F5): Agregar / Renombrar / Eliminar +
"⬅️ Menú". Agregar y Renombrar no pueden evitar pedir un nombre por texto
(la categoría nueva todavía no existe) — el botón solo arranca ese flujo
(`handler._iniciar_pending_category_action`).

### `build_categorias_eliminar_menu(category_names: list[str]) -> dict`
Hoja de "Categorías → Eliminar" (Fase F5): un botón por categoría
existente, referenciada por índice (mismo motivo que en Corregir), más
"⬅️ Menú". Tocar una la elimina de inmediato — sí queda 100% resuelto por
botón, sin pedir texto.

### `build_categorias_renombrar_menu(category_names: list[str]) -> dict`
Hoja de "Categorías → Renombrar" (Fase F5): un botón por categoría
existente (para elegir cuál renombrar), más "⬅️ Menú". El nombre nuevo no
se puede resolver con un botón (todavía no existe), así que tocar una
categoría aquí solo arranca el flujo de texto para el nombre nuevo.

## Dependencias
Ninguna — funciones puras, sin llamadas de red ni a otros módulos.
