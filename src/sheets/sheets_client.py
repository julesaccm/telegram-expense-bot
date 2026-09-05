"""
Cliente mínimo de Google Sheets API (vía urllib) para crear el Sheet
de gastos en el Drive del usuario y, más adelante, escribir filas.
"""

import json
import urllib.request

from common.http_client import urlopen_with_retries

SHEETS_API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
HEADERS_ROW = ["Fecha", "Monto", "Categoría", "Descripción"]


def _request(url: str, access_token: str, method: str = "GET", body: dict = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    })
    with urlopen_with_retries(req, timeout=10) as response:
        return json.loads(response.read().decode())


def get_sheet_id(access_token: str, spreadsheet_id: str, sheet_title: str = "Gastos") -> int:
    """
    Consulta el sheet_id interno real de una pestaña por su título.
    Útil para autocorregir registros que se guardaron antes de que se
    empezara a capturar el sheet_id al crear el Sheet.
    """
    url = f"{SHEETS_API_URL}/{spreadsheet_id}?fields=sheets.properties"
    data = _request(url, access_token, method="GET")
    for sheet in data.get("sheets", []):
        props = sheet.get("properties", {})
        if props.get("title") == sheet_title:
            return props["sheetId"]
    raise ValueError(f"No se encontró la pestaña '{sheet_title}' en el spreadsheet.")


def create_expense_sheet(access_token: str) -> tuple[str, int]:
    """
    Crea el spreadsheet y le agrega la fila de encabezados.
    Regresa (spreadsheet_id, sheet_id) — sheet_id es el id interno de la
    pestaña "Gastos", necesario para poder borrar filas después.
    """
    create_body = {
        "properties": {"title": "Gastos - Bot de Telegram"},
        "sheets": [{"properties": {"title": "Gastos"}}],
    }
    created = _request(SHEETS_API_URL, access_token, method="POST", body=create_body)
    spreadsheet_id = created["spreadsheetId"]
    sheet_id = created["sheets"][0]["properties"]["sheetId"]

    update_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:D1?valueInputOption=RAW"
    _request(update_url, access_token, method="PUT", body={"values": [HEADERS_ROW]})

    return spreadsheet_id, sheet_id


def append_expense_row(access_token: str, spreadsheet_id: str, row: list) -> None:
    """Agrega una fila de gasto al final del Sheet."""
    append_url = (
        f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:D1:append"
        "?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
    )
    _request(append_url, access_token, method="POST", body={"values": [row]})


def delete_last_row(access_token: str, spreadsheet_id: str, sheet_id: int) -> list | None:
    """
    Borra la última fila de datos (no toca el encabezado).
    Regresa la fila borrada (para confirmarle al usuario qué se deshizo),
    o None si no había ningún gasto registrado todavía.
    """
    values_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A:D"
    data = _request(values_url, access_token, method="GET")
    rows = data.get("values", [])

    # rows[0] es el encabezado; si solo hay encabezado (o nada), no hay qué borrar.
    if len(rows) <= 1:
        return None

    last_row = rows[-1]
    last_row_index = len(rows) - 1  # índice 0-based de la última fila con datos

    batch_update_url = f"{SHEETS_API_URL}/{spreadsheet_id}:batchUpdate"
    body = {
        "requests": [{
            "deleteDimension": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": last_row_index,
                    "endIndex": last_row_index + 1,
                }
            }
        }]
    }
    _request(batch_update_url, access_token, method="POST", body=body)

    return last_row
