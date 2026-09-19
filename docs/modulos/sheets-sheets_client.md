# `src/sheets/sheets_client.py`

Cliente de Google Sheets API (vía `urllib`, sin `google-api-python-client`)
para crear el Sheet del usuario, escribir gastos, y borrar el último
registro (`/deshacer`).

## Constantes
- `HEADERS_ROW = ["Fecha", "Monto", "Categoría", "Descripción", "Método de pago"]`
  (5 columnas desde la Fase C3; antes eran 4)

## Funciones

### `create_expense_sheet(access_token: str) -> tuple[str, int]`
1. Crea un spreadsheet nuevo titulado "Gastos - Bot de Telegram" (queda en
   el Drive del usuario dueño del `access_token`, no en el del
   desarrollador).
2. Le agrega la fila de encabezados en la hoja "Gastos".
3. Regresa `(spreadsheet_id, sheet_id)` — el `sheet_id` es el id interno
   de la pestaña, necesario para `delete_last_row` (Fase 8: antes solo se
   regresaba `spreadsheet_id`, se agregó `sheet_id` al implementar
   `/deshacer`).

### `ensure_payment_method_column(access_token, spreadsheet_id) -> None`
Migración del esquema viejo de 4 columnas (Fase C3): revisa el
encabezado real de la fila 1 y lo actualiza a `HEADERS_ROW` si no
incluye ya "Método de pago" en la posición correcta. Idempotente. Se
llama desde `handler._finish_registering_expense` **una sola vez por
usuario** (con el flag `sheet_migrated` en DynamoDB), no en cada gasto.

### `get_all_rows(access_token, spreadsheet_id) -> list`
Regresa todas las filas de datos (sin el encabezado), con
`valueRenderOption=UNFORMATTED_VALUE`. Usado por `/resumen` (Fase E).

### `get_last_row(access_token, spreadsheet_id) -> tuple[int, list] | None`
Regresa `(número_de_fila_1indexed, valores)` de la última fila con datos,
o `None` si el Sheet solo tiene el encabezado. Usa
`valueRenderOption=UNFORMATTED_VALUE` a propósito: sin esto, la API
regresa los números como texto formateado, lo que rompería el tipo de
dato si se vuelve a escribir ese mismo valor sin cambios (Fase C4,
`/corregir` reescribe la fila sin tocar el monto).

### `update_row(access_token, spreadsheet_id, row_number, row_values) -> None`
Sobreescribe una fila completa por su número (1-indexed). Usado por
`/corregir` (Fase C4).

### `append_expense_row(access_token: str, spreadsheet_id: str, row: list) -> None`
Agrega una fila al final de la hoja "Gastos" (rango `A1:E1`, 5 columnas
desde la Fase C3).

### `delete_last_row(access_token, spreadsheet_id, sheet_id) -> list | None`
Borra la última fila de datos (nunca el encabezado). Reutiliza
`get_last_row` internamente (refactor de la Fase C4, antes duplicaba esa
lectura). Si hay datos, borra la última fila vía `batchUpdate` +
`deleteDimension`, y regresa esa fila (para que el handler le confirme
al usuario qué se borró).

### `get_sheet_id(access_token, spreadsheet_id, sheet_title="Gastos") -> int`
Consulta el `sheet_id` real de una pestaña por su título. Se usa para
**autocorregir** registros de usuario guardados antes de que se empezara
a capturar `sheet_id` en `create_expense_sheet` (ver
`docs/fases/fase-06-07-extraccion-sheets.md`, sección del comando
`/deshacer`, para el contexto completo del bug y su fix).

## Manejo de errores transitorios
Todas las llamadas HTTP de este módulo pasan por
`common.http_client.urlopen_with_retries`, que reintenta automáticamente
ante errores transitorios (503, 429, 502, 504) con backoff exponencial.
Ver `docs/modulos/common-http_client.md` y el incidente real documentado
en `docs/fases/fase-09-pruebas.md`.

## Dependencias
Ninguna externa — solo `json` y `urllib.request` de la librería estándar
(más el helper interno `common.http_client`).
