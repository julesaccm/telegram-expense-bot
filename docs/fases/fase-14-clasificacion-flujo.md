# Fase C2 — Integrar la clasificación al flujo de registro

## Objetivo
Conectar el motor de la Fase C1 (`classifier.py`) al registro real de
gastos: clasificar automáticamente cuando hay coincidencia, preguntar
**una sola vez** cuando no la hay, y enseñar la palabra al instante con
la respuesta.

## Flujo implementado

```
Usuario: Almuerzo $15
         (classify() encuentra "almuerzo" en Comida)
Bot:     ✅ Registrado: $15.00 — Comida (Almuerzo $15)
```

```
Usuario: Veterinario para mi mascota $300
         (classify() no encuentra coincidencia -> "cae en Otros")
Bot:     ¿Qué categoría es este gasto de $300.00?
         Tus categorías: Comida, Transporte, ...
         Escribe el nombre de una existente, o una nueva...
Usuario: Salud
         (learn() aprende "veterinario" y "mascota" en Salud;
          se registra el gasto pendiente con esa categoría)
Bot:     ✅ Registrado: $300.00 — Salud (Veterinario para mi mascota $300)
```

La siguiente vez que el usuario mande algo con "veterinario", ya no se le
pregunta — `classify()` encuentra la coincidencia aprendida.

## Mecanismo de "gasto pendiente"

Como Lambda no tiene memoria entre invocaciones, el monto y la
descripción ya extraídos se guardan temporalmente en DynamoDB
(`pending_expense`, ver `storage/dynamo_client.py`) mientras se espera la
respuesta de categoría.

- **Timeout: 20 minutos** (`PENDING_EXPENSE_TIMEOUT_MINUTES` en
  `handler.py`). Si el usuario no responde a tiempo, el siguiente mensaje
  se trata como un gasto nuevo (no como respuesta a la pregunta vieja) —
  el pendiente expirado se descarta en silencio.
- **`/cancelar`** — descarta el gasto pendiente explícitamente, sin
  registrar nada.
- **Cualquier mensaje ambiguo (no reconocido como comando) mientras hay
  un pendiente vigente se interpreta SIEMPRE como la respuesta** a esa
  pregunta — decisión de diseño validada explícitamente en la sesión de
  planeación (ver `fase-11-plan-mejoras-post-mvp.md`).
- **Si llega un comando reconocido** (`/start`, `/reautorizar`,
  `/deshacer`, `/ayuda`, `/categorias`) mientras hay un pendiente, se
  cancela automáticamente (con aviso breve) y el comando se ejecuta
  normalmente — evita que un pendiente viejo interfiera con el uso
  normal del bot.

## Bugs reales encontrados y corregidos (probando con datos reales, no solo diseñando)

### 1. El símbolo `$` se aprendía como palabra clave
Al aprender de un mensaje como `"Veterinario para mi mascota $300"`, el
etiquetador de spaCy clasificó `$` como `PROPN` (nombre propio) en vez de
símbolo — un error del modelo. **Fix:** se agregó un filtro `is_alpha`
(¿el token es puramente alfabético?) en `_candidate_lemmas` y
`_learnable_lemmas`, independiente de la categoría gramatical que le
haya asignado el etiquetador. Esto es más robusto que confiar solo en
`pos_`.

### 2. "veterinario" NO se aprendía (el caso que sí importaba)
El mismo mensaje de prueba reveló que spaCy etiquetó "veterinario" como
**adjetivo** (`ADJ`), no sustantivo (`NOUN`) — ambiguo gramaticalmente en
español, y el modelo "sm" se equivocó en este contexto informal. Como
`_learnable_lemmas` solo aceptaba `NOUN`/`PROPN`, esta palabra clave se
perdía. **Fix:** se amplió `_LEARNABLE_POS` para incluir también `ADJ`,
manteniendo la exclusión de `VERB` (para seguir sin aprender
"gastar"/"pagar", presentes en casi cualquier mensaje).

### 3. Bug de aislamiento en `storage/dynamo_client.py` (misma familia que el de `encryption.py`, Fase B)
Al escribir la prueba de integración completa (`test_pending_expense_flow.py`,
con `moto` simulando DynamoDB de verdad), aparecieron errores
`NoCredentialsError` en pruebas que antes pasaban solas. Causa idéntica a
la de `encryption.py`: `_table` se creaba **una sola vez al importar el
módulo**. Si otro archivo de prueba importaba (aunque fuera
indirectamente) `storage.dynamo_client` antes de que el mock de `moto`
estuviera activo, ese objeto quedaba "amarrado" a intentar usar
credenciales reales para el resto de la sesión de `pytest`.

**Fix:** se reemplazó el `_table` cacheado a nivel de módulo por una
función `_get_table()` que crea el recurso de DynamoDB **en cada
llamada**, sin caché. El costo es mínimo (crear el objeto es una
operación local, no hace ninguna llamada de red) y elimina por completo
la dependencia del orden de imports — mismo principio que ya se aplicó en
`oauth/encryption.py`.

## Detalle técnico: `Decimal` en DynamoDB
DynamoDB (vía el recurso de alto nivel de boto3) no acepta `float`
directamente para valores numéricos — hay que usar `Decimal`.
`save_pending_expense` convierte pasando primero por `str(amount)` (para
no arrastrar imprecisión de punto flotante binario hacia el `Decimal`), y
`_resolve_pending_category` en `handler.py` convierte de vuelta a `float`
al leerlo (`float(pending["amount"])`), ya que la escritura en Sheets
serializa a JSON, y `json.dumps` no sabe serializar `Decimal`. Probado
explícitamente con `moto` antes de escribir el resto del código (ver
`tests/test_pending_expense_flow.py`).

## Pruebas
- `tests/test_pending_expense_flow.py` — 8 pruebas de integración con
  `moto` (DynamoDB real simulado) + `unittest.mock` (solo para
  Telegram/Google, que si necesitan credenciales reales). Cubren: match
  directo sin preguntar, pregunta única + aprendizaje, categoría nueva
  creada al vuelo, `/cancelar`, aviso de "no hay nada que cancelar",
  cancelación automática por otro comando, y expiración del timeout.
- Requiere `moto` — agregado a `requirements-dev.txt`.

## Pendiente para la Fase C3
- Método de pago (detección en el mensaje + default configurable).
- Columna nueva "Método de pago" en el Sheet.
- Migración del esquema viejo de 4 columnas.
