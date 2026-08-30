# Fase 5 — Flujo OAuth completo

## Objetivo
Que cada usuario autorice al bot con su propia cuenta de Google, y que el
bot cree automáticamente su Sheet de gastos y guarde el acceso de forma
segura para reutilizarlo en cada registro futuro.

## Flujo implementado

1. Usuario ejecuta `/start` → el bot responde con un link de autorización
   de Google (construido con `GOOGLE_CLIENT_ID`, scope `drive.file`, y
   `state=<chat_id>` para identificar al usuario cuando Google regrese).
2. Usuario autoriza en Google → Google redirige a
   `<FUNCTION_URL>/oauth/callback?code=...&state=<chat_id>`.
3. Lambda intercambia el `code` por `access_token` y `refresh_token`
   llamando al endpoint de token de Google.
4. Con el `access_token`, se crea un Google Sheet nuevo en el Drive del
   usuario ("Gastos - Bot de Telegram") con encabezados
   `Fecha | Monto | Categoría | Descripción`.
5. El `refresh_token` se cifra (Fernet/AES, librería `cryptography`) y se
   guarda en DynamoDB junto con el `spreadsheet_id`, indexado por `chat_id`.
6. El bot confirma por Telegram que el Sheet quedó listo.

## Infraestructura nueva creada

### Tabla DynamoDB
- Nombre: `telegram-expense-bot-tokens`.
- Partition key: `chat_id` (String).
- Modo de capacidad: **Bajo demanda** (pay-per-request).
- Cifrado en reposo: clave administrada por AWS (por defecto, sin costo
  extra).
- Permisos: se agregó la política `AmazonDynamoDBFullAccess` al rol
  `telegram-expense-bot-lambda-role` (para MVP; se puede restringir a la
  tabla específica más adelante).

### Llave de cifrado de la app
Generada localmente (nunca en el chat de desarrollo, para que solo el
desarrollador la tenga):
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Guardada como `ENCRYPTION_KEY` en `.env` y en las variables de entorno de
Lambda.

## Código agregado
Ver `docs/modulos/` para el detalle de cada archivo. Resumen:
- `src/oauth/google_oauth.py` — construir el link de autorización,
  intercambiar código por tokens, refrescar el access token.
- `src/oauth/encryption.py` — cifrar/descifrar el refresh token.
- `src/sheets/sheets_client.py` — crear el Sheet y (a futuro) escribir
  filas de gastos.
- `src/storage/dynamo_client.py` — guardar/leer los datos del usuario en
  DynamoDB.
- `src/telegram/bot.py` — envío de mensajes (se separó del handler).
- `src/handler.py` — se actualizó para enrutar entre el webhook de
  Telegram (`POST /`) y el callback de OAuth (`GET /oauth/callback`).

## Despliegue
Como se agregó la dependencia externa `cryptography` (no viene incluida en
el runtime de Lambda), el paquete `.zip` se armó incluyendo la librería
compilada para Linux:
```bash
pip install --platform manylinux2014_x86_64 --implementation cp \
  --python-version 3.13 --only-binary=:all: --target build cryptography
```
Se agregaron nuevas variables de entorno en Lambda: `ENCRYPTION_KEY`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`,
`DYNAMODB_TABLE_NAME`. Se subió también el timeout de la función de 3s a
15s (las llamadas de red a Google tardan más que un simple echo).

## Problemas encontrados y solución

- **`Unable to import module 'handler': .../_rust.abi3.so: cannot open
  shared object file`**: la librería `cryptography` se empaquetó para
  `x86_64`, pero la función Lambda estaba configurada como `arm64`
  (quedó así al recrearla en us-east-1 durante la Fase 2). Solución:
  se cambió la arquitectura de la función a `x86_64` en Configuración
  general y se volvió a subir el mismo `.zip`.
- **Error genérico de Google "Se produjo un error" al autenticar con
  passkey**: no relacionado con el proyecto — fue un problema del método
  de verificación de 2 pasos con passkey/Bluetooth en el navegador
  integrado de Telegram. Se resolvió usando "Probar otro método" y
  autenticando con contraseña.

## Resultado
Flujo end-to-end confirmado: `/start` → autorización real con Google →
Sheet creado en Drive con las columnas correctas → confirmación recibida
en Telegram.

## Pendiente para fases futuras
- Agregar un flag de entorno para prender/apagar el respaldo de LLM en el
  motor de extracción (Fase 6), ej. `LLM_FALLBACK_ENABLED=true/false`.
- Restringir los permisos de `AmazonDynamoDBFullAccess` a solo la tabla
  específica (least privilege).
