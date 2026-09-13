# `src/extraction/payment.py`

Detección y normalización de método de pago (Fase C3). A diferencia de
las categorías, no usa spaCy — el método de pago es binario y fijo
(Efectivo/Tarjeta), así que basta con coincidencia simple de palabras
clave, sin lematización ni aprendizaje.

## Funciones

### `detect_payment_method(text: str) -> str | None`
Busca una mención explícita de método de pago en el texto. Regresa
`"Efectivo"`, `"Tarjeta"`, o `None` si no se menciona ninguno. Ignora
puntuación pegada a la palabra (ej. `"tarjeta,"` sigue matcheando).

Palabras reconocidas:
- Efectivo: `efectivo`, `efec`, `cash`, `contado`
- Tarjeta: `tarjeta`, `tarj`, `card`, `credito`, `crédito`, `debito`, `débito`

### `normalize_payment_answer(text: str) -> str | None`
Alias de `detect_payment_method`, usado semánticamente para interpretar
la respuesta directa del usuario a "¿efectivo o tarjeta?" (misma lógica,
nombre distinto para dejar claro el contexto de uso en `handler.py`).

## Dependencias
Ninguna externa — solo strings de la librería estándar.

## Pruebas
`tests/test_payment.py` — 8 casos, incluyendo variantes y puntuación.
