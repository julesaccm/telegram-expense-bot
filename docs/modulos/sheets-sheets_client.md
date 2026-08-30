# `src/sheets/sheets_client.py`

Cliente mínimo de Google Sheets API (vía `urllib`, sin
`google-api-python-client`) para crear el Sheet del usuario y, en la
Fase 7, escribir cada gasto.

## Constantes
- `HEADERS_ROW = ["Fecha", "Monto", "Categoría", "Descripción"]`

## Funciones

### `create_expense_sheet(access_token: str) -> str`
1. Crea un spreadsheet nuevo titulado "Gastos - Bot de Telegram" (queda en
   el Drive del usuario dueño del `access_token`, no en el del
   desarrollador).
2. Le agrega la fila de encabezados en la hoja "Gastos".
3. Regresa el `spreadsheet_id`.

### `append_expense_row(access_token: str, spreadsheet_id: str, row: list) -> None`
Agrega una fila al final del Sheet. **Aún no se usa** — se conecta al flujo
principal en la Fase 7, cuando el motor de extracción (Fase 6) entregue los
datos del gasto.

## Dependencias
Ninguna externa — solo `json` y `urllib.request` de la librería estándar.
