# Fase 2 — Infraestructura AWS (Lambda + Function URL)

## Objetivo
Tener un endpoint HTTPS público que reciba las solicitudes del webhook de
Telegram, respaldado por una función Lambda.

## Pasos realizados

### 1. Rol IAM
- Servicio: **IAM** (no confundir con **IAM Identity Center**, que es para
  SSO corporativo y no aplica aquí).
- IAM → Roles → Crear rol → tipo de entidad: *AWS service* → caso de uso:
  *Lambda*.
- Política adjunta: `AWSLambdaBasicExecutionRole` (permite escribir logs en
  CloudWatch).
- Nombre: `telegram-expense-bot-lambda-role`.
- Más adelante (Fase 5) se le agregó también `AmazonDynamoDBFullAccess`.

### 2. Función Lambda
- Runtime: Python 3.13 (o el más reciente disponible).
- Nombre: `telegram-expense-bot`.
- Rol de ejecución: el creado en el paso anterior.

### 3. Function URL
- Configuración → URL de función → Crear URL de función.
- Tipo de autenticación: **NONE** (Telegram llama sin credenciales de AWS;
  la seguridad se agrega después vía secret token en el propio payload,
  Fase 3).
- CORS: sin marcar (no aplica, no se llama desde un navegador).

## Problema encontrado y solución
- **Región "México (centro)" no soporta Function URLs.** Es una región
  relativamente nueva de AWS sin el catálogo completo de características.
  Solución: se recreó la función Lambda en **us-east-1 (N. Virginia)**, que
  sí las soporta. El rol IAM no tuvo que recrearse porque es un recurso
  global.
- **Arquitectura arm64 vs x86_64.** Al recrear la función en us-east-1 quedó
  configurada con arquitectura `arm64` por defecto, pero las dependencias
  Python compiladas (usadas desde la Fase 5, ej. `cryptography`) se
  empaquetaron para `x86_64`. Esto causó el error:
  `Unable to import module 'handler': .../_rust.abi3.so: cannot open shared
  object file`. Solución: se cambió la arquitectura de la función a
  **x86_64** en Configuración general.

## Resultado
- Function URL activa, ej. `https://xxxxxxxx.lambda-url.us-east-1.on.aws/`.
- Guardada como base para `GOOGLE_REDIRECT_URI` (+ `/oauth/callback`).

## Decisión de convención
- **Toda la infraestructura AWS del proyecto (Lambda, DynamoDB) vive en
  us-east-1**, para evitar problemas de disponibilidad de características
  como los descritos arriba.
