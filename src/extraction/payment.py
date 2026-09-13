"""
Detección de método de pago (Fase C3).

A diferencia de la categoría, el método de pago es binario y fijo
(Efectivo o Tarjeta) — no requiere spaCy ni aprendizaje, solo coincidencia
simple de palabras clave. Filosofía igual a las categorías: minimizar
preguntas.

1. Si el mensaje menciona explícitamente el método -> se usa directo.
2. Si no, el caller usa el default del usuario (o pregunta si no hay
   default todavía — ver handler.py).
"""

_EFECTIVO_KEYWORDS = {"efectivo", "efec", "cash", "contado"}
_TARJETA_KEYWORDS = {"tarjeta", "tarj", "card", "credito", "crédito", "debito", "débito"}

# Separadores comunes en un mensaje de gasto (no queremos que "tarjeta."
# o "efectivo," no matcheen por el signo de puntuación pegado).
_STRIP_CHARS = ".,;:!?$"


def _tokenize(text: str) -> set[str]:
    words = text.lower().split()
    return {w.strip(_STRIP_CHARS) for w in words}


def detect_payment_method(text: str) -> str | None:
    """
    Busca una mención explícita de método de pago en el texto.
    Regresa "Efectivo", "Tarjeta", o None si no se menciona ninguno.
    Si el mensaje menciona ambos (raro), gana el primero que aparezca.
    """
    words = _tokenize(text)

    if words & _EFECTIVO_KEYWORDS and words & _TARJETA_KEYWORDS:
        # Caso raro: menciona ambos. Se resuelve por orden de aparición.
        for word in text.lower().split():
            cleaned = word.strip(_STRIP_CHARS)
            if cleaned in _EFECTIVO_KEYWORDS:
                return "Efectivo"
            if cleaned in _TARJETA_KEYWORDS:
                return "Tarjeta"

    if words & _EFECTIVO_KEYWORDS:
        return "Efectivo"
    if words & _TARJETA_KEYWORDS:
        return "Tarjeta"
    return None


def normalize_payment_answer(text: str) -> str | None:
    """
    Interpreta la respuesta directa del usuario a "¿efectivo o tarjeta?".
    Regresa "Efectivo", "Tarjeta", o None si no se reconoce nada.
    """
    return detect_payment_method(text)
