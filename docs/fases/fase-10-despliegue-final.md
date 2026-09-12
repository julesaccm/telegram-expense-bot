# Fase 10 — Empaquetado y despliegue final

## Objetivo
Dejar un proceso repetible para desplegar cambios de código, y una
checklist de revisión antes de considerar el MVP "listo".

## Scripts de empaquetado

En vez de repetir a mano el comando de `pip install --platform ...` cada
vez que se toca código (como se hizo manualmente en las Fases 5 a 8), se
agregaron scripts:

- `scripts/deploy.sh` (Linux/Mac)
- `scripts/deploy.ps1` (Windows PowerShell)

Ambos hacen lo mismo: limpian el build anterior, copian `src/`, instalan
`cryptography` compilada para la arquitectura de Lambda (**x86_64**,
Python 3.13 — ver Fase 2/5 sobre por qué esa arquitectura específica), y
generan `lambda-deploy.zip` listo para subir.

## Checklist de despliegue final

### Infraestructura AWS
- [ ] Función Lambda en **us-east-1**, arquitectura **x86_64**.
- [ ] Timeout de al menos **25 segundos** (llamadas de red a Google + hasta
      3 reintentos automáticos con backoff ante errores transitorios como
      503 — ver incidente documentado en `fase-09-pruebas.md`).
- [ ] **Memoria de al menos 1024 MB** (desde la Fase C1: `spacy` +
      `numpy`/`thinc`/`blis` necesitan bastante más RAM solo para
      importarse que las dependencias anteriores. Con el default de
      128/512 MB, el bot dejaba de responder por completo — ver
      `docs/fases/fase-11-docker-ecr.md`, sección de memoria. En Lambda,
      la memoria también determina el CPU asignado, así que poca memoria
      afecta la velocidad de *todo*, no solo el uso de RAM).
- [ ] Rol IAM (`telegram-expense-bot-lambda-role`) con únicamente:
      `AWSLambdaBasicExecutionRole` + permisos de DynamoDB sobre la tabla
      específica del proyecto.
- [ ] Usuario IAM personal (no usuario raíz) con la política de mínimo
      privilegio de `infra/iam-policy-telegram-expense-bot.json`, y MFA
      activado.
- [ ] Tabla DynamoDB `telegram-expense-bot-tokens` en modo bajo demanda.

### Variables de entorno en Lambda (todas configuradas)
Ver `docs/variables-de-entorno.md` para el detalle de cada una:
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `ENCRYPTION_KEY`,
`DYNAMODB_TABLE_NAME`, `LLM_FALLBACK_ENABLED` (confirmar que está en
`false` a menos que se quiera el respaldo activo), `LLM_API_KEY` (solo si
se activa el LLM), `LLM_MODEL`.

### Google Cloud
- [ ] Webhook de Telegram registrado (`setWebhook`) apuntando a la
      Function URL correcta.
- [ ] `GOOGLE_REDIRECT_URI` en `.env`/Lambda coincide **exactamente** con
      el URI de redirección autorizado en Google Cloud Console.
- [ ] Scope OAuth sigue siendo únicamente `drive.file` (no sensible).
- [ ] Usuarios de prueba agregados si la app sigue en estado "Prueba" (o
      publicada, si ya se decidió abrir el bot a cualquier usuario).

### Seguridad
- [ ] `.env` nunca se subió al repositorio (verificar `.gitignore`).
- [ ] Ningún token/secreto real se compartió fuera del entorno de
      desarrollo local.
- [ ] `TELEGRAM_WEBHOOK_SECRET` configurado y validado (probar mandando
      una solicitud sin el header — debe regresar 403).
- [ ] `ENCRYPTION_KEY` respaldada en un lugar seguro fuera del código (si
      se pierde, todos los refresh tokens guardados quedan inutilizables).

### Funcional
- [ ] Checklist completa de `docs/fases/fase-09-pruebas.md` ejecutada
      contra el bot desplegado.
- [ ] `pytest tests/` pasa en verde.

## Pendientes conocidos (fuera de alcance del MVP actual)
- Restringir el permiso `AmazonDynamoDBFullAccess` del rol de Lambda a
  solo la tabla específica (least privilege más estricto).
- `/deshacer` solo revierte el último gasto, uno a la vez (sin historial
  de deshacer múltiple).
- No hay comando para editar un gasto ya registrado (solo borrar el
  último o editar el Sheet directamente).
- El respaldo LLM no tiene límite de gasto/tope de uso configurado del
  lado de la API del proveedor — si se activa en producción, revisar los
  límites de facturación de esa cuenta por separado.
