"""
Cliente mínimo de Google Sheets API (vía urllib) para crear el Sheet
de gastos en el Drive del usuario y, más adelante, escribir filas.
"""

import json
import urllib.request

from common.http_client import urlopen_with_retries

SHEETS_API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
HEADERS_ROW = ["Fecha", "Monto", "Categoría", "Descripción", "Método de pago"]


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

    update_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:E1?valueInputOption=RAW"
    _request(update_url, access_token, method="PUT", body={"values": [HEADERS_ROW]})

    return spreadsheet_id, sheet_id


def ensure_payment_method_column(access_token: str, spreadsheet_id: str) -> None:
    """
    Migración del esquema viejo de 4 columnas (sin "Método de pago"):
    revisa el encabezado real y lo actualiza si hace falta. Idempotente
    — si ya está migrado, no hace ningún cambio.
    """
    url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:E1"
    data = _request(url, access_token, method="GET")
    current_header = (data.get("values") or [[]])[0]

    if len(current_header) >= 5 and current_header[4] == "Método de pago":
        return  # ya migrado, nada que hacer

    update_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:E1?valueInputOption=RAW"
    _request(update_url, access_token, method="PUT", body={"values": [HEADERS_ROW]})


def append_expense_row(access_token: str, spreadsheet_id: str, row: list) -> None:
    """Agrega una fila de gasto al final del Sheet."""
    append_url = (
        f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A1:E1:append"
        "?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
    )
    _request(append_url, access_token, method="POST", body={"values": [row]})


def get_all_rows(access_token: str, spreadsheet_id: str) -> list:
    """
    Regresa todas las filas de datos del Sheet (sin el encabezado), con
    valueRenderOption=UNFORMATTED_VALUE para que los montos vengan como
    números reales, no texto formateado. Usado por /resumen (Fase E).
    """
    values_url = (
        f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A:E"
        "?valueRenderOption=UNFORMATTED_VALUE"
    )
    data = _request(values_url, access_token, method="GET")
    rows = data.get("values", [])
    return rows[1:] if len(rows) > 1 else []


def get_last_row(access_token: str, spreadsheet_id: str) -> tuple[int, list] | None:
    """
    Regresa (número_de_fila_1indexed, valores) de la última fila con
    datos, o None si el Sheet solo tiene el encabezado (o está vacío).

    Usa valueRenderOption=UNFORMATTED_VALUE a propósito: sin esto, la API
    regresa los números como texto formateado (ej. "$15.00" en vez de
    15), lo que rompería el tipo de dato si luego se vuelve a escribir
    ese mismo valor sin cambios (como hace /corregir con el monto).
    """
    values_url = (
        f"{SHEETS_API_URL}/{spreadsheet_id}/values/Gastos!A:E"
        "?valueRenderOption=UNFORMATTED_VALUE"
    )
    data = _request(values_url, access_token, method="GET")
    rows = data.get("values", [])

    if len(rows) <= 1:  # rows[0] es el encabezado
        return None

    row_number = len(rows)  # 1-indexed, coincide con el número real de fila en el Sheet
    return row_number, rows[-1]


def update_row(access_token: str, spreadsheet_id: str, row_number: int, row_values: list) -> None:
    """Sobreescribe una fila específica (1-indexed, ej. 2 = primera fila de datos) con nuevos valores."""
    range_ = f"Gastos!A{row_number}:E{row_number}"
    update_url = f"{SHEETS_API_URL}/{spreadsheet_id}/values/{range_}?valueInputOption=RAW"
    _request(update_url, access_token, method="PUT", body={"values": [row_values]})


def delete_last_row(access_token: str, spreadsheet_id: str, sheet_id: int) -> list | None:
    """
    Borra la última fila de datos (no toca el encabezado).
    Regresa la fila borrada (para confirmarle al usuario qué se deshizo),
    o None si no había ningún gasto registrado todavía.
    """
    last = get_last_row(access_token, spreadsheet_id)
    if last is None:
        return None

    row_number, row_values = last
    last_row_index = row_number - 1  # índice 0-based que espera batchUpdate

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

    return row_values
