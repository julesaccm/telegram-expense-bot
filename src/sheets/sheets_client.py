"""
Cliente mínimo de Google Sheets API (vía urllib) para crear el Sheet
de gastos en el Drive del usuario y, más adelante, escribir filas.
"""

import json
import urllib.request

SHEETS_API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
HEADERS_ROW = ["Fecha", "Monto", "Categoría", "Descripción"]


def _request(url: str, access_token: str, method: str = "GET", body: dict = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode())


def create_expense_sheet(access_token: str) -> str:
    """Crea el spreadsheet y le agrega la fila de encabezados. Regresa el spreadsheet_id."""
    create_body = {
        "properties": {"title": "Gastos - Bot de Telegram"},
        "sheets": [{"properties": {"title": "Gastos"}}],
    }
    created = _request(SHEETS_API_URL, access_token, method="POST", body=create_body)
    spreadsheet_id = created["spreadsheetId"]

    update_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:D1?valueInputOption=RAW"
    _request(update_url, access_token, method="PUT", body={"values": [HEADERS_ROW]})

    return spreadsheet_id


def append_expense_row(access_token: str, spreadsheet_id: str, row: list) -> None:
    """Agrega una fila de gasto al final del Sheet. Se usa en la Fase 7."""
    append_url = (
        f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:D1:append"
        "?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
    )
    _request(append_url, access_token, method="POST", body={"values": [row]})
