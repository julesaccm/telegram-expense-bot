# Fase C4 — `/corregir` y reintento automático tras `/reautorizar`

## Objetivo
Cerrar la Fase C con dos redes de seguridad: poder arreglar un error de
clasificación/método de pago sin borrar y volver a escribir el gasto, y
no perder datos si el token de Google falla justo cuando ya se había
resuelto todo (categoría y método de pago).

## Comando `/corregir`

- `/corregir categoria <nueva>` — corrige la categoría del **último**
  gasto registrado.
- `/corregir pago <efectivo|tarjeta>` — corrige el método de pago del
  último gasto. **No** toca el `default_payment_method` general del
  usuario (corregir una transacción puntual no implica que el default
  esté mal).

### Ajuste del aprendizaje al corregir categoría
Cuando se corrige la categoría, no solo se actualiza la fila en el
Sheet — también se ajusta el diccionario de palabras clave del usuario:
1. `unlearn(categories, descripcion, categoria_vieja)` — quita las
   palabras clave de la descripción de la categoría incorrecta.
2. `learn(categories, descripcion, categoria_nueva)` — las enseña en la
   categoría correcta.

Así, la próxima vez que aparezca una palabra parecida, el bot ya no
repite el mismo error.

### Nuevo en `sheets_client.py`: leer y sobreescribir una fila específica
- `get_last_row(access_token, spreadsheet_id) -> (row_number, values) | None`
  — regresa la última fila con datos y su número real en el Sheet (no
  solo los valores, como hacía `delete_last_row` antes). Usa
  `valueRenderOption=UNFORMATTED_VALUE` a propósito: sin esto, la API
  regresa los números como texto formateado (ej. `"$15.00"`), lo que
  rompería el tipo de dato al volver a escribir ese mismo valor sin
  cambios — justo lo que hace `/corregir` con el monto, que nunca se
  toca.
- `update_row(access_token, spreadsheet_id, row_number, row_values)` —
  sobreescribe una fila completa por su número.
- `delete_last_row` se refactorizó para reutilizar `get_last_row`
  internamente (menos código duplicado).

**Efecto secundario notado y corregido:** con `UNFORMATTED_VALUE`, el
monto que regresa `/deshacer` ahora es un número real, no un string ya
formateado — se ajustó el mensaje de confirmación de `/deshacer`
(`handle_undo`) para formatearlo explícitamente con `.2f` y que no se
vea distinto a como se veía antes (ej. evitar `$15.0` en vez de `$15.00`).

## Reintento automático tras `/reautorizar`

**El problema que resuelve:** antes de esta fase, si el token de Google
fallaba justo cuando el bot ya tenía categoría y método de pago
resueltos (el peor momento posible, justo antes de escribir en el
Sheet), esos datos se perdían — el usuario tenía que reautorizar y
volver a escribir el gasto completo desde cero.

**La solución:**
1. `_finish_registering_expense` ahora captura el fallo de
   `refresh_access_token` directamente (en vez de delegarlo a
   `_get_valid_access_token`, que no sabe nada de "datos que preservar").
   Si falla, guarda el gasto completo (monto, categoría, descripción,
   método de pago) en una **lista** de reintentos pendientes
   (`storage.dynamo_client.save_pending_retry`) y avisa al usuario que no
   hace falta volver a escribirlo.
2. `handle_oauth_callback`, en el camino de reconexión de un usuario
   existente (`/reautorizar` exitoso), llama a
   `_attempt_pending_retries` — reintenta automáticamente **todos** los
   gastos pendientes de esa lista, usando el `access_token` recién
   obtenido del intercambio de código (no hace falta refrescarlo de
   nuevo). Confirma cuáles se registraron con éxito, y si alguno vuelve a
   fallar, se queda guardado para el siguiente intento (no se pierde).

**¿Por qué una lista y no un solo valor?** Si el token sigue inválido y
el usuario intenta registrar *otro* gasto antes de reautorizar, un
diseño de "un solo pendiente" perdería el primero al guardar el segundo.
Se usa `list_append` de DynamoDB (con `if_not_exists` para crear la
lista si no existía) — probado explícitamente con `moto` para confirmar
que agregar un segundo elemento no borra el primero (ver
`docs/fases/fase-14-clasificacion-flujo.md`... la prueba específica está
en el historial de esta fase, ver `tests/test_correction_and_retry.py`
indirectamente al validar `save_pending_retry`).

## Pruebas
`tests/test_correction_and_retry.py` — 9 pruebas de integración con
`moto`, cubriendo:
- `/corregir categoria` actualiza el Sheet y ajusta el aprendizaje
  (resta de la vieja, suma a la nueva).
- `/corregir categoria` sin ningún gasto registrado avisa en vez de
  fallar.
- `/corregir categoria` con un nombre nuevo lo crea.
- `/corregir pago` actualiza el Sheet sin tocar el default general.
- `/corregir pago` con un valor inválido lo rechaza.
- `/corregir` con un subcomando desconocido pide el uso correcto.
- Un token inválido guarda el gasto como pendiente en vez de perderlo.
- `/reautorizar` reintenta automáticamente el pendiente — **de punta a
  punta**: falla el registro, se guarda, se simula la reautorización, y
  se confirma que el gasto aparece escrito sin que el usuario lo haya
  vuelto a mandar.
- Reautorizar sin nada pendiente no manda ningún mensaje de más.

## Con esto, la Fase C queda completa
C1 (motor de clasificación) → C2 (integración al flujo + aprendizaje) →
C3 (método de pago + columna nueva) → C4 (corrección + resiliencia). Las
siguientes fases del plan post-MVP son D (`/ayer`, `/fecha`) y E
(`/resumen`).
