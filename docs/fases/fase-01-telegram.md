# Fase 1 — Registro del bot en Telegram

## Objetivo
Obtener un bot de Telegram funcional y su token de acceso.

## Pasos realizados
1. Se abrió una conversación con **@BotFather** en Telegram.
2. Se ejecutó el comando `/newbot`.
3. Se definió un nombre para mostrar y un username único terminado en `bot`.
4. BotFather regresó el token en formato `123456789:AAHdq...` — es la única
   vez que se muestra tan directo (se puede regenerar después si se pierde).

## Resultado
- Token guardado en `.env` como `TELEGRAM_BOT_TOKEN`.

## Notas
- El token nunca se compartió en el chat de desarrollo ni se subió a GitHub
  (protegido por `.gitignore`).
