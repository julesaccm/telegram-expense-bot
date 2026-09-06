# `src/extraction/parser.py`

Motor de extracción de monto y categoría a partir de mensajes en lenguaje
natural. Implementa la estrategia de dos niveles definida en la Fase 6:
reglas primero, LLM como respaldo opcional.

## Constantes
- `LLM_FALLBACK_ENABLED` — leído de la variable de entorno del mismo
  nombre. **Default `False`**. Solo se activa con el valor exacto
  `"true"` (ver `docs/fases/fase-06-07-extraccion-sheets.md`, sección
  sobre este flag, para el detalle de por qué esto está reforzado
  explícitamente).
- `CATEGORY_KEYWORDS` — diccionario de categoría → lista de palabras
  clave (`Comida`, `Transporte`, `Entretenimiento`, `Salud`,
  `Servicios`). Se evalúan en ese orden; la primera que matchea gana.
- `DEFAULT_CATEGORY = "Otros"` — cuando ninguna palabra clave matchea.
- `AMOUNT_PATTERN` — regex que encuentra un número con `$` opcional y
  hasta 2 decimales (acepta coma o punto).

## Funciones

### `extract_expense(text: str) -> dict | None`
Punto de entrada del módulo. Intenta reglas primero
(`_extract_with_rules`); si no encuentran monto y el flag está activo,
intenta el respaldo LLM (`_extract_with_llm`). Registra en CloudWatch
Logs cuál camino se tomó y por qué (útil para auditar el comportamiento
del flag).

Regresa `None` si no se pudo interpretar el mensaje como un gasto.

Formato de retorno cuando sí se extrae:
```python
{"amount": float, "category": str, "description": str, "source": "reglas" | "llm"}
```

### `_extract_with_rules(text: str) -> dict | None`
Busca el primer número en el texto con `AMOUNT_PATTERN` y adivina la
categoría con `_guess_category`. La `description` guardada es el texto
completo original del usuario (sin recortar).

### `_extract_with_llm(text: str) -> dict | None`
Llama a la API de Anthropic (`https://api.anthropic.com/v1/messages`) con
un system prompt que le pide responder únicamente JSON. Si `LLM_API_KEY`
no está configurada, se omite con un log de advertencia (no lanza error).
Cualquier excepción (red, JSON inválido, etc.) se captura y regresa
`None` en vez de propagar el error.

### `_guess_category(text: str) -> str`
Búsqueda simple de palabras clave (case-insensitive) contra
`CATEGORY_KEYWORDS`.

## Variables de entorno usadas
`LLM_FALLBACK_ENABLED`, `LLM_API_KEY`, `LLM_MODEL` (default:
`claude-haiku-4-5-20251001`).

## Dependencias
Ninguna externa — `json`, `os`, `re`, `urllib.request` de la librería
estándar. (El respaldo LLM llama a la API de Anthropic directamente por
HTTP, sin el SDK oficial, para no agregar otra dependencia al paquete de
Lambda.)

## Pruebas
Cubierto en `tests/test_parser.py` — ver `docs/fases/fase-09-pruebas.md`
para el detalle de qué casos se prueban automáticamente.
