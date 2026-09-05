"""
Reintentos con backoff exponencial para llamadas HTTP a APIs externas
(Google OAuth, Sheets). Evita que un error transitorio (503, 429, 502,
504) del lado del proveedor se traduzca directamente en una falla para el
usuario.
"""

import time
import urllib.error
import urllib.request

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def urlopen_with_retries(
    req: urllib.request.Request,
    timeout: int = 10,
    max_retries: int = 3,
    backoff_base_seconds: float = 0.5,
):
    """
    Como urllib.request.urlopen, pero reintenta automáticamente ante
    errores transitorios del servidor (no ante errores del cliente como
    401/403/404, que no se arreglan solos).

    Regresa el objeto de respuesta (mismo comportamiento que urlopen).
    Lanza la excepción original si se agotan los reintentos.
    """
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            last_exception = exc
            if exc.code not in RETRYABLE_STATUS_CODES or attempt == max_retries:
                raise
            wait_seconds = backoff_base_seconds * (2 ** attempt)
            print(
                f"HTTP {exc.code} (intento {attempt + 1}/{max_retries + 1}). "
                f"Reintentando en {wait_seconds:.1f}s..."
            )
            time.sleep(wait_seconds)
        except urllib.error.URLError as exc:
            # Problemas de red/timeout también pueden ser transitorios.
            last_exception = exc
            if attempt == max_retries:
                raise
            wait_seconds = backoff_base_seconds * (2 ** attempt)
            print(
                f"Error de red ({exc}) (intento {attempt + 1}/{max_retries + 1}). "
                f"Reintentando en {wait_seconds:.1f}s..."
            )
            time.sleep(wait_seconds)

    raise last_exception  # pragma: no cover - inalcanzable en la práctica
