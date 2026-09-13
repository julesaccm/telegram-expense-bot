# Fase B — Categorías personalizadas por usuario

## Objetivo
Que cada usuario tenga su propio diccionario `{categoría: [palabras
clave]}`, administrable con `/categorias`, como base de datos para la
clasificación automática que llega en la Fase C.

## ⚠️ Importante: la clasificación de gastos AÚN NO usa esto

Esta fase es solo la infraestructura de datos y el comando de
administración. El registro de gastos (`handle_expense_message` en
`handler.py`) sigue clasificando con el motor viejo de la Fase 6
(`extraction/parser.py`, palabras clave globales fijas) — ese cambio de
motor es exactamente el trabajo de la Fase C. Se decidió así a propósito,
para no dejar un estado intermedio donde se bloquee el registro de gastos
por un dato (`categories`) que todavía no afecta nada.

## Qué se agregó

### `src/storage/dynamo_client.py`
- `DEFAULT_CATEGORIES` — mismo contenido que el `CATEGORY_KEYWORDS` global
  que ya existía en `extraction/parser.py` (Comida, Transporte,
  Entretenimiento, Salud, Servicios, Otros con sus palabras clave), ahora
  como punto de partida editable por usuario en vez de una lista fija
  para todos.
- `save_user(...)` ahora acepta un parámetro opcional `categories` (si no
  se pasa, usa `DEFAULT_CATEGORIES`) — los usuarios nuevos quedan con
  categorías precargadas desde el momento en que autorizan por primera
  vez.
- `save_categories(chat_id, categories)` — guarda/reemplaza el diccionario
  completo.

### `src/handler.py` — comando `/categorias`
- `/categorias` — lista las categorías actuales (con vista previa de
  hasta 5 palabras clave por categoría).
- `/categorias agregar <nombre>` — agrega una categoría vacía (sin
  duplicar, comparación sin importar mayúsculas/minúsculas).
- `/categorias eliminar <nombre>` — la elimina. **No** modifica ni borra
  el historial ya registrado en el Sheet con esa categoría, solo deja de
  sugerirse a futuro. No se puede eliminar la última categoría restante.
- `/categorias renombrar <vieja>, <nueva>` (separadas por coma, ya que
  los nombres de categoría pueden tener espacios). El historial en el
  Sheet conserva el nombre viejo — no se reescriben filas pasadas.
  Rechaza el renombrado si ya existe una categoría con el nombre nuevo
  (para no combinar dos categorías por accidente sin que el usuario lo
  pida explícitamente).

### Migración de usuarios existentes (autocorrección, mismo patrón que `sheet_id` en la Fase 8)
Si un usuario ya existente (de antes de la Fase B) usa `/categorias` y su
registro no tiene el campo `categories`, se le precarga
`DEFAULT_CATEGORIES` automáticamente y se le avisa del cambio — sin
necesidad de reautorizar nada.

## Funciones puras (testeables sin AWS/Telegram)
Para poder probar el parsing de argumentos sin depender de servicios
externos, se separaron dos funciones puras en `handler.py`:
- `_parse_categorias_command(text)` — separa `/categorias <subcomando>
  <argumento>` en sus partes.
- `_find_category_key(categories, name)` — busca una categoría por
  nombre, sin importar mayúsculas/minúsculas.

Cubiertas en `tests/test_categorias.py` (9 casos).

## Bug encontrado y corregido de paso: aislamiento de pruebas en `encryption.py`

Al agregar `tests/test_categorias.py` (que importa `handler.py`, que a su
vez importa `oauth.encryption`), aparecieron fallos nuevos en
`tests/test_encryption.py` que antes pasaban perfectamente. Causa: el
módulo `oauth/encryption.py` leía `ENCRYPTION_KEY` **una sola vez al
importarse** y construía el objeto `Fernet` en ese momento. Si algún
import (aunque fuera indirecto, vía `handler.py`) ocurría antes de que
`test_encryption.py` fijara su propia llave de prueba, el módulo quedaba
"congelado" sin llave para el resto de la sesión de `pytest` — Python no
vuelve a ejecutar un módulo ya importado.

**Fix:** `encryption.py` ahora lee `ENCRYPTION_KEY` y construye el
`Fernet` en cada llamada a `encrypt`/`decrypt`, no al importar. Esto
elimina el acoplamiento al orden de import, y de paso es un diseño más
robusto en general (por ejemplo, ante cualquier escenario futuro donde el
proceso viva más tiempo del esperado).

## Pendiente para la Fase C
- Reemplazar el motor de clasificación de `extraction/parser.py` (Fase 6,
  palabras clave globales) por uno que use spaCy + el diccionario
  `categories` por usuario de esta fase, con matching exacto por lema y
  semántico por vectores como respaldo.
- Ahí es donde `handle_expense_message` empezará a leer y escribir
  realmente el campo `categories` del usuario en cada gasto.
