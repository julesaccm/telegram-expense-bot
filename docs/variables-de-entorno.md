# Variables de entorno

Todas viven en `.env` (para desarrollo/documentación local — **nunca se
sube a GitHub**, está en `.gitignore`) y deben configurarse también como
variables de entorno reales en la función Lambda (Configuración →
Variables de entorno).

| Variable | Origen | Descripción |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | @BotFather (Fase 1) | Token del bot de Telegram. |
| `TELEGRAM_WEBHOOK_SECRET` | Generado localmente (Fase 3) | Valida que las solicitudes al webhook realmente vengan de Telegram. |
| `GOOGLE_CLIENT_ID` | Google Cloud Console → Credenciales (Fase 4) | Identifica la app ante Google durante OAuth. |
| `GOOGLE_CLIENT_SECRET` | Google Cloud Console → Credenciales (Fase 4) | Secreto asociado al Client ID. |
| `GOOGLE_REDIRECT_URI` | Function URL de Lambda + `/oauth/callback` (Fase 2 + 4) | A dónde redirige Google tras la autorización. |
| `ENCRYPTION_KEY` | Generado localmente con `Fernet.generate_key()` (Fase 5) | Cifra/descifra el refresh token antes de guardarlo en DynamoDB. |
| `DYNAMODB_TABLE_NAME` | Nombre fijo de la tabla creada (Fase 5) | `telegram-expense-bot-tokens`. |
| `LLM_API_KEY` | Fase 6 | Llave de la API de Anthropic para el respaldo de extracción. Por sí sola **no activa** el respaldo. |
| `LLM_FALLBACK_ENABLED` | Fase 6 | Flag `true`/`false` (default `false`) para prender o apagar el respaldo de LLM. **Solo se activa con el valor exacto `"true"`** — confirmado y reforzado con logging explícito en CloudWatch. |
| `LLM_MODEL` | Fase 6 | Modelo usado para el respaldo. Default: `claude-haiku-4-5-20251001`. |

## Notas de seguridad
- Ningún valor real de estas variables se compartió en el chat de
  desarrollo; los secretos se generaron y guardaron directamente en la
  máquina local del desarrollador.
- `.env` está cubierto por `.gitignore`, así que nunca se sube al
  repositorio.
