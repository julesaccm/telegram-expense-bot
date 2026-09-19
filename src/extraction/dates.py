"""
Parseo y validación de fechas para el registro de gastos (Fase D:
/ayer, /fecha), y cálculo de "hoy" en zona horaria de México en vez de
UTC (usado también por el registro normal — ver nota abajo).

Nota importante: el proyecto usaba UTC para calcular la fecha de "hoy"
en cada gasto. Eso es un bug real para un usuario en México (UTC-6): a
partir de las 6pm hora local, UTC ya es "mañana", así que un gasto
registrado en la noche quedaba con la fecha del día siguiente. Se
corrige aquí de una vez, usando America/Mexico_City consistentemente
(mismo huso horario que se usará para /resumen en la Fase E).
"""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("America/Mexico_City")

_DATE_PATTERN = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def hoy_mexico() -> datetime:
    """Fecha y hora actual en zona horaria de México."""
    return datetime.now(TIMEZONE)


def fecha_hoy_iso() -> str:
    """Fecha de hoy (hora de México) en formato YYYY-MM-DD, para guardar en el Sheet."""
    return hoy_mexico().strftime("%Y-%m-%d")


def fecha_ayer_iso() -> str:
    """Fecha de ayer (hora de México) en formato YYYY-MM-DD."""
    return (hoy_mexico() - timedelta(days=1)).strftime("%Y-%m-%d")


def inicio_semana_iso() -> str:
    """Lunes de la semana actual (hora de México), en formato YYYY-MM-DD."""
    hoy = hoy_mexico()
    lunes = hoy - timedelta(days=hoy.weekday())
    return lunes.strftime("%Y-%m-%d")


def inicio_mes_iso() -> str:
    """Primer día del mes actual (hora de México), en formato YYYY-MM-DD."""
    return hoy_mexico().replace(day=1).strftime("%Y-%m-%d")


def inicio_anio_iso() -> str:
    """Primer día del año actual (hora de México), en formato YYYY-MM-DD."""
    return hoy_mexico().replace(month=1, day=1).strftime("%Y-%m-%d")


def parse_fecha_argumento(text: str) -> tuple[str | None, str | None]:
    """
    Parsea un argumento de fecha en formato DD/MM/AAAA (el que usan los
    usuarios en México).

    Regresa (fecha_iso, error): exactamente uno de los dos es None.
    - Válida y no futura: ("YYYY-MM-DD", None)
    - Inválida, o fecha futura: (None, "mensaje explicando por qué")
    """
    match = _DATE_PATTERN.match(text.strip())
    if not match:
        return None, "Formato de fecha inválido. Usa DD/MM/AAAA, ej. 03/09/2026."

    day, month, year = (int(g) for g in match.groups())
    try:
        fecha = datetime(year, month, day, tzinfo=TIMEZONE)
    except ValueError:
        return None, "Esa fecha no existe. Revisa el día y el mes."

    if fecha.date() > hoy_mexico().date():
        return None, "No puedo registrar gastos con fecha futura — es para gastos pasados, no para planear."

    return fecha.strftime("%Y-%m-%d"), None
