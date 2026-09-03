"""
Motor de extracción de monto y categoría a partir de mensajes en lenguaje
natural.

Estrategia:
1. Reglas/regex (rápido, gratis, cubre la mayoría de los casos).
2. Si las reglas no logran extraer un monto Y el flag LLM_FALLBACK_ENABLED
   está en "true", se usa un LLM como respaldo para casos ambiguos.

El flag existe para poder apagar el respaldo de LLM en cualquier momento
(por ejemplo, para controlar el costo variable por mensaje) sin tocar
código ni redesplegar nada más que la variable de entorno.
"""

import json
import os
import re
import urllib.request

LLM_FALLBACK_ENABLED = os.environ.get("LLM_FALLBACK_ENABLED", "false").lower() == "true"
LLM_API_KEY = os.environ.get("LLM_API_KEY")
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-4-5-20251001")

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"

# Categorías reconocidas y palabras clave asociadas (orden = prioridad).
CATEGORY_KEYWORDS = {
    "Comida": ["almuerzo", "comida", "cena", "desayuno", "restaurante", "cafe", "café", "snack", "antojo"],
    "Transporte": ["uber", "taxi", "gasolina", "camion", "camión", "metro", "peaje", "estacionamiento", "didi"],
    "Entretenimiento": ["cine", "netflix", "spotify", "salida", "boletos", "concierto", "videojuego"],
    "Salud": ["farmacia", "medicina", "doctor", "consulta", "hospital"],
    "Servicios": ["luz", "agua", "internet", "renta", "telefono", "teléfono"],
}
DEFAULT_CATEGORY = "Otros"

# Busca un número con opcional símbolo de moneda y decimales: $15, 15.50, 20 pesos
AMOUNT_PATTERN = re.compile(r"\$?\s?(\d+(?:[.,]\d{1,2})?)")


def _guess_category(text: str) -> str:
    lowered = text.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return category
    return DEFAULT_CATEGORY


def _extract_with_rules(text: str) -> dict | None:
    match = AMOUNT_PATTERN.search(text)
    if not match:
        return None

    amount_str = match.group(1).replace(",", ".")
    try:
        amount = float(amount_str)
    except ValueError:
        return None

    return {
        "amount": amount,
        "category": _guess_category(text),
        "description": text.strip(),
        "source": "reglas",
    }


def _extract_with_llm(text: str) -> dict | None:
    if not LLM_API_KEY:
        print("LLM_FALLBACK_ENABLED=true pero falta LLM_API_KEY. Se omite el respaldo.")
        return None

    categories = ", ".join(list(CATEGORY_KEYWORDS.keys()) + [DEFAULT_CATEGORY])
    system_prompt = (
        "Extrae el monto y la categoría de un gasto a partir de un mensaje en "
        "español. Responde ÚNICAMENTE con JSON, sin texto adicional, en este "
        'formato: {"amount": <número>, "category": "<una de: ' + categories + '>", '
        '"description": "<breve descripción>"}. Si el mensaje no describe un '
        'gasto, responde {"amount": null}.'
    )

    payload = json.dumps({
        "model": LLM_MODEL,
        "max_tokens": 200,
        "system": system_prompt,
        "messages": [{"role": "user", "content": text}],
    }).encode("utf-8")

    req = urllib.request.Request(
        ANTHROPIC_API_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-api-key": LLM_API_KEY,
            "anthropic-version": "2023-06-01",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            result = json.loads(response.read().decode())
        raw_text = result["content"][0]["text"].strip()
        parsed = json.loads(raw_text)

        if not parsed.get("amount"):
            return None

        return {
            "amount": float(parsed["amount"]),
            "category": parsed.get("category", DEFAULT_CATEGORY),
            "description": parsed.get("description", text.strip()),
            "source": "llm",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"Error en el respaldo LLM: {exc}")
        return None


def extract_expense(text: str) -> dict | None:
    """
    Intenta extraer {amount, category, description} de un mensaje.
    Regresa None si no se pudo interpretar como un gasto.
    """
    result = _extract_with_rules(text)
    if result:
        return result

    if not LLM_FALLBACK_ENABLED:
        print(
            "Reglas no encontraron un monto y LLM_FALLBACK_ENABLED no está "
            "en 'true' (valor actual: "
            f"{os.environ.get('LLM_FALLBACK_ENABLED', '<no configurada>')}). "
            "No se llama al LLM."
        )
        return None

    print("Reglas no encontraron un monto. LLM_FALLBACK_ENABLED=true, usando respaldo LLM.")
    return _extract_with_llm(text)
