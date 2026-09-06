# `src/oauth/google_oauth.py`

Implementa el flujo OAuth 2.0 con Google usando únicamente la librería
estándar de Python (`urllib`), para no depender de `google-auth-oauthlib`
en el paquete de Lambda.

## Funciones

### `build_auth_url(chat_id: str) -> str`
Construye la URL a la que se manda al usuario para autorizar. Incluye:
- `scope=https://www.googleapis.com/auth/drive.file`
- `access_type=offline` (necesario para recibir `refresh_token`)
- `prompt=consent` (fuerza a que Google regrese `refresh_token` siempre,
  incluso si el usuario ya había autorizado antes)
- `state=<chat_id>` (así se identifica al usuario cuando Google redirige
  de vuelta al callback)

### `exchange_code(code: str) -> dict`
Intercambia el código de un solo uso por `access_token` y `refresh_token`,
llamando al endpoint `https://oauth2.googleapis.com/token`.

### `refresh_access_token(refresh_token: str) -> dict`
Obtiene un `access_token` nuevo a partir del `refresh_token` guardado. Se
usa en `handler._get_valid_access_token`, compartida por el registro de
gastos y `/deshacer`, para escribir/borrar en Sheets sin pedir
autorización de nuevo — a menos que Google indique que el token ya no es
válido (expiración o revocación), en cuyo caso se le pide al usuario
`/reautorizar`.

## Manejo de errores transitorios
Las llamadas a los endpoints de Google pasan por
`common.http_client.urlopen_with_retries`, que reintenta automáticamente
ante errores transitorios (503, 429, 502, 504) con backoff exponencial.
Ver `docs/modulos/common-http_client.md`.

## Variables de entorno usadas
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`.
