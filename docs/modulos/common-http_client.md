# `src/common/http_client.py`

Helper de reintentos con backoff exponencial para llamadas HTTP a APIs
externas (Google OAuth y Sheets). Se creó tras un incidente real en
producción (ver `docs/fases/fase-09-pruebas.md`, sección "Incidente real
detectado durante las pruebas manuales"): un 503 transitorio de Google
Sheets hacía fallar el registro de un gasto sin necesidad, ya que era un
error recuperable con solo reintentar.

## Funciones

### `urlopen_with_retries(req, timeout=10, max_retries=3, backoff_base_seconds=0.5)`
Envoltura de `urllib.request.urlopen` que:
- Reintenta automáticamente ante códigos de estado transitorios:
  `429`, `500`, `502`, `503`, `504` (constante `RETRYABLE_STATUS_CODES`).
- Reintenta también ante errores de red genéricos (`URLError`, ej.
  timeouts).
- **No** reintenta ante errores del cliente (401, 403, 404, etc.) — esos
  no se arreglan solos, así que fallan de inmediato.
- Usa backoff exponencial: `0.5s, 1s, 2s` por defecto entre intentos.
- Si se agotan los reintentos, relanza la excepción original.

## Dónde se usa
- `src/oauth/google_oauth.py` → `_post_form` (intercambio y refresco de
  tokens de Google).
- `src/sheets/sheets_client.py` → `_request` (todas las llamadas a la API
  de Sheets: crear hoja, escribir, leer, borrar filas).

## Pruebas
Cubierto en `tests/test_http_client.py`, que simula (sin red real) el
incidente exacto: 503 dos veces seguidas y éxito al tercer intento, un
error de cliente que no se reintenta, y el agotamiento de reintentos.

## Dependencias
Ninguna externa — solo `time` y `urllib` de la librería estándar.
