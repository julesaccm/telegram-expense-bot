"""
Construcción de teclados inline para el bot (Fase 1: infraestructura).

Los menús concretos (principal, submenús de /resumen, /pago, etc.) se
agregan en las fases siguientes; este módulo solo provee el helper genérico
para convertir botones (texto, callback_data) al formato que espera la API
de Telegram.
"""


def remove_keyboard() -> dict:
    """
    `reply_markup` para quitarle el teclado inline a un mensaje ya
    enviado (vía `telegram.bot.edit_message_reply_markup`). Un
    `inline_keyboard` vacío es la forma en que la API de Telegram espera
    que se le pida "ya no muestres ningún botón aquí" — pasar `None` no
    sirve para esto (`edit_message_reply_markup` simplemente no incluiría
    el campo en la llamada, y el teclado viejo se queda como estaba).
    """
    return {"inline_keyboard": []}


def inline_keyboard(rows: list[list[tuple[str, str]]]) -> dict:
    """
    Convierte una lista de filas de botones a un `reply_markup` de teclado
    inline. Cada fila es una lista de tuplas (texto_visible, callback_data).

    callback_data tiene un límite de 64 bytes impuesto por Telegram — los
    callback_data que se definan en fases siguientes deben respetarlo.

    Ejemplo:
        inline_keyboard([
            [("📊 Resumen", "menu:resumen"), ("📂 Categorías", "menu:categorias")],
            [("❓ Ayuda", "menu:ayuda")],
        ])
    """
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": callback_data} for text, callback_data in row]
            for row in rows
        ]
    }


def build_main_menu() -> dict:
    """
    Menú principal (Fase 2): los botones que ya están completamente
    resueltos (Deshacer, Reautorizar, Ayuda) llaman directo a la misma
    lógica que sus comandos de texto. Resumen, Pago, Corregir y
    Categorías abren su propio submenú (Fases 3 y 5).
    """
    return inline_keyboard([
        [("📊 Resumen", "menu:resumen")],
        [("📂 Categorías", "menu:categorias"), ("💳 Método de pago", "menu:pago")],
        [("✏️ Corregir último", "menu:corregir"), ("🗑️ Deshacer último", "menu:deshacer")],
        [("🔁 Reautorizar", "menu:reautorizar"), ("❓ Ayuda", "menu:ayuda")],
    ])


def build_resumen_menu() -> dict:
    """Submenú de /resumen (Fase 3): periodo fijo, sin texto libre."""
    return inline_keyboard([
        [("Semana", "resumen:semana"), ("Mes", "resumen:mes"), ("Año", "resumen:anio")],
        [("⬅️ Menú", "menu:volver")],
    ])


def build_pago_menu() -> dict:
    """Submenú de /pago (Fase 3): solo cambia el default, valores fijos."""
    return inline_keyboard([
        [("💵 Efectivo", "pago:efectivo"), ("💳 Tarjeta", "pago:tarjeta")],
        [("⬅️ Menú", "menu:volver")],
    ])


def build_corregir_menu() -> dict:
    """Submenú de /corregir (Fase 3): elegir qué corregir del último gasto."""
    return inline_keyboard([
        [("📂 Categoría", "corregir:categoria"), ("💳 Método de pago", "corregir:pago")],
        [("⬅️ Menú", "menu:volver")],
    ])


def build_corregir_pago_menu() -> dict:
    """Submenú de /corregir pago (Fase 3): valores fijos, igual que build_pago_menu."""
    return inline_keyboard([
        [("💵 Efectivo", "corregir:pago:efectivo"), ("💳 Tarjeta", "corregir:pago:tarjeta")],
        [("⬅️ Menú", "menu:volver")],
    ])


def build_corregir_categoria_menu(category_names: list[str]) -> dict:
    """
    Submenú de /corregir categoria (Fase 3): un botón por cada categoría
    existente del usuario (se referencian por índice en el callback_data,
    no por nombre, para no toparse con el límite de 64 bytes de Telegram
    ni con caracteres especiales) más una opción para escribirla a mano,
    por si el usuario quiere una categoría que todavía no existe.
    """
    rows = [[(name, f"corregir:categoria:idx:{i}")] for i, name in enumerate(category_names)]
    rows.append([("✏️ Otra (escribir)", "corregir:categoria:otra")])
    rows.append([("⬅️ Menú", "menu:volver")])
    return inline_keyboard(rows)


def build_pendiente_categoria_menu(category_names: list[str]) -> dict:
    """
    Botones para la pregunta pendiente "¿qué categoría es este gasto?"
    (Fase 4). Mismo esquema por índice que build_corregir_categoria_menu.
    No lleva botón "Volver": esto no es un submenú de navegación, es una
    pregunta puntual sobre un gasto que se está registrando.
    """
    rows = [[(name, f"pendiente:categoria:idx:{i}")] for i, name in enumerate(category_names)]
    rows.append([("✏️ Otra (escribir abajo)", "pendiente:categoria:otra")])
    return inline_keyboard(rows)


def build_pendiente_pago_menu() -> dict:
    """Botones para la pregunta pendiente "¿efectivo o tarjeta?" (Fase 4)."""
    return inline_keyboard([
        [("💵 Efectivo", "pendiente:pago:efectivo"), ("💳 Tarjeta", "pendiente:pago:tarjeta")],
    ])


def build_categorias_menu() -> dict:
    """
    Submenú de /categorias (Fase 5): Agregar y Renombrar necesitan un
    nombre que todavía no existe, así que solo arrancan el flujo de texto
    (ver `_iniciar_pending_category_action` en handler.py) — no se puede
    evitar escribir ahí. Eliminar sí queda 100% resuelto por botón.
    """
    return inline_keyboard([
        [("➕ Agregar", "categorias:agregar"), ("✏️ Renombrar", "categorias:renombrar")],
        [("🗑️ Eliminar", "categorias:eliminar")],
        [("⬅️ Menú", "menu:volver")],
    ])


def build_categorias_eliminar_menu(category_names: list[str]) -> dict:
    """Elegir cuál categoría eliminar (Fase 5): un botón por categoría, referenciada por índice."""
    rows = [[(name, f"categorias:eliminar:idx:{i}")] for i, name in enumerate(category_names)]
    rows.append([("⬅️ Menú", "menu:volver")])
    return inline_keyboard(rows)


def build_categorias_renombrar_menu(category_names: list[str]) -> dict:
    """
    Elegir cuál categoría renombrar (Fase 5). El nombre nuevo no se puede
    resolver con un botón (todavía no existe), así que tocar una de estas
    solo arranca el flujo de texto para el nombre nuevo.
    """
    rows = [[(name, f"categorias:renombrar:idx:{i}")] for i, name in enumerate(category_names)]
    rows.append([("⬅️ Menú", "menu:volver")])
    return inline_keyboard(rows)
