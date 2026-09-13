# Fase C3 — Método de pago y columna nueva en el Sheet

## Objetivo
Registrar si un gasto fue en Efectivo o Tarjeta, con la misma filosofía
de mínima fricción que las categorías: detectar la mención explícita en
el mensaje, o usar un default configurable, preguntando solo cuando
ninguna de las dos aplica — y esa respuesta se vuelve el default para
siempre.

## Archivo nuevo: `src/extraction/payment.py`

Detección simple por palabras clave (no requiere spaCy — el método de
pago es binario y fijo, no hay nada que "aprender" como con las
categorías):

- `detect_payment_method(text) -> "Efectivo" | "Tarjeta" | None` — busca
  menciones explícitas: `efectivo`/`efec`/`cash`/`contado` →
  `"Efectivo"`; `tarjeta`/`tarj`/`card`/`credito`/`crédito`/`debito`/`débito`
  → `"Tarjeta"`.
- `normalize_payment_answer(text)` — mismo detector, usado para
  interpretar la respuesta directa a "¿efectivo o tarjeta?".

## Flujo de resolución (en `handler.py`)

Tras resolver la categoría (igual que en C2), se resuelve el método de
pago en `_resolve_payment_and_finish`:

1. **¿El mensaje lo menciona explícitamente?** → se usa, sin preguntar.
2. **¿El usuario ya tiene un default guardado?** → se usa ese, sin
   preguntar.
3. **Ninguna de las dos** → se pregunta una sola vez. La respuesta se
   guarda como el nuevo default (`save_default_payment_method`) — la
   próxima vez que no haya mención explícita, ya no se pregunta.

## Comando `/pago`
- `/pago` — muestra el default actual, o avisa que no hay ninguno
  configurado todavía.
- `/pago default efectivo` / `/pago default tarjeta` — lo configura
  manualmente, sin esperar a que se pregunte solo.

## La cadena de dos preguntas (el caso más delicado de este diseño)

Un gasto nuevo puede necesitar **dos** aclaraciones seguidas: categoría
desconocida **y** sin default de pago. Se resuelven secuencialmente, no
en un solo mensaje — cada `pending_expense` tiene un campo `step`
(`"categoria"` o `"metodo_pago"`) que indica cuál se está esperando:

```
Usuario: Veterinario para mi mascota $300
Bot:     ¿Qué categoría es este gasto de $300.00? ...
Usuario: Salud
         (aprende "veterinario"/"mascota" en Salud, pero AÚN no registra
          — ahora falta el método de pago)
Bot:     ¿Este gasto de $300.00 (Salud) fue en Efectivo o Tarjeta? ...
Usuario: Tarjeta
         (se guarda como default, y AHORA sí se registra el gasto completo)
Bot:     ✅ Registrado: $300.00 — Salud (Tarjeta) (Veterinario para mi mascota $300)
```

`_resolve_pending_step` distingue el `step` guardado para saber cómo
interpretar la respuesta. Un `pending_expense` de antes de la Fase C3
(sin `step` guardado) se trata como `"categoria"` por compatibilidad —
no debería existir ninguno real dado el timeout corto de 20 minutos,
pero es una salvaguarda barata.

## Columna nueva y migración del Sheet

`HEADERS_ROW` pasó de 4 a 5 columnas (`+ "Método de pago"`). Para
usuarios con un Sheet viejo (4 columnas), `sheets_client.ensure_payment_method_column`
revisa el encabezado real y lo actualiza si hace falta — es idempotente
(no rompe nada si ya está migrado).

**Optimización:** esta verificación **no se hace en cada gasto** — se
guarda un flag `sheet_migrated: True` en DynamoDB
(`mark_sheet_migrated`) la primera vez que se confirma, y las siguientes
veces se omite por completo. Probado explícitamente en
`test_migracion_del_sheet_se_llama_una_sola_vez`.

## Pruebas
- `tests/test_payment.py` — 8 pruebas del detector de palabras clave
  (puras, sin dependencias).
- `tests/test_payment_flow.py` — 7 pruebas de integración con `moto`,
  incluyendo la cadena completa de dos preguntas, el default que se
  guarda solo, una respuesta no reconocida que no pierde el progreso, y
  la migración del Sheet llamándose una sola vez.
- Se actualizó `tests/test_pending_expense_flow.py` (Fase C2) para
  configurar un default de pago en su setup — sin esto, esas pruebas
  (enfocadas en categorías) también se detenían en la nueva pregunta de
  método de pago. No es un bug, es el comportamiento nuevo esperado;
  esas pruebas ahora aíslan explícitamente lo que quieren probar.

## Pendiente para la Fase C4
- `/corregir categoria <nueva>` y `/corregir pago <efectivo|tarjeta>`
  para el último gasto, ajustando el aprendizaje.
- Reintento automático del guardado si el token falla justo después de
  ya tener categoría y método de pago resueltos (actualmente, si esto
  pasa, los datos se pierden y hay que volver a mandar el gasto completo
  tras `/reautorizar` — la versión "elegante" con reintento automático
  es explícitamente trabajo de C4).
