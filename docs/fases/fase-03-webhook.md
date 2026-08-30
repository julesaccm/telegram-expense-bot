# Fase 3 — Webhook y registro con secret token

## Objetivo
Que Lambda reciba los mensajes de Telegram de forma segura (validando que
la solicitud realmente venga de Telegram) y responda al usuario.

## Pasos realizados

### 1. Generar el secret token
En PowerShell (Windows) o bash (Linux/Mac):
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```
Guardado en `.env` como `TELEGRAM_WEBHOOK_SECRET`.

### 2. Código del webhook (`src/handler.py`, versión inicial)
- Valida el header `X-Telegram-Bot-Api-Secret-Token` contra
  `TELEGRAM_WEBHOOK_SECRET`. Si no coincide, responde `403`.
- Parsea el `body` del evento (JSON del update de Telegram).
- Extrae `chat_id` y `text` del mensaje.
- Responde al usuario vía `sendMessage` de la API de Telegram (usando
  `urllib.request`, sin dependencias externas en esta fase).

### 3. Despliegue a Lambda
- Se empaquetó `src/handler.py` en un `.zip` y se subió vía consola
  (Código → Cargar desde → Archivo .zip).
- Se agregaron las variables de entorno `TELEGRAM_BOT_TOKEN` y
  `TELEGRAM_WEBHOOK_SECRET` en Configuración → Variables de entorno.

### 4. Registro del webhook con Telegram
Se llamó (desde el navegador) al endpoint `setWebhook` de la API de
Telegram:
```
https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=<FUNCTION_URL>&secret_token=<TELEGRAM_WEBHOOK_SECRET>
```
Respuesta esperada: `{"ok":true,"result":true,"description":"Webhook was set"}`.

## Problemas encontrados y solución
- **404 al llamar `setWebhook`**: causado por un error al copiar el token
  del bot en la URL (faltaba una parte). Se corrigió copiando el token
  completo.
- **403 al correr el "evento de prueba" en la consola de Lambda**: esto
  **no fue un error real** — el evento de prueba manual no incluye el
  header de secret token, así que la función lo rechaza correctamente.
  Confirma que la validación de seguridad funciona.

## Resultado
Al mandar un mensaje real al bot en Telegram, responde con:
`Recibido: <mensaje> (Aún no proceso el gasto, solo confirmo recepción)`
