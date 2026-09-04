# Documentación — Bot de Registro de Gastos vía Telegram

Este directorio concentra la documentación operativa del proyecto: qué se hizo en
cada fase, los comandos usados, y qué hace cada módulo del código.

## Estructura

- `fases/` — una nota por fase del plan de trabajo, con los pasos realizados,
  decisiones tomadas y problemas resueltos.
- `modulos/` — referencia de cada archivo de `src/`: qué hace, qué recibe,
  qué regresa y de qué variables de entorno depende.
- `comandos.md` — comandos de terminal usados durante el desarrollo (git, AWS,
  generación de llaves, etc.), listos para copiar/pegar.
- `variables-de-entorno.md` — catálogo de todas las variables usadas en `.env`
  y en Lambda, con su propósito.

## Estado del proyecto

| Fase | Estado |
| --- | --- |
| 1 — Registro del bot en Telegram | ✅ Completa |
| 2 — Infraestructura AWS (Lambda + Function URL) | ✅ Completa |
| 3 — Webhook y secret token | ✅ Completa |
| 4 — Google Cloud + pantalla de consentimiento OAuth | ✅ Completa |
| 5 — Flujo OAuth completo | ✅ Completa |
| 6 — Motor de extracción (reglas + LLM opcional) | ✅ Completa |
| 7 — Integración con Google Sheets API (escritura) | ✅ Completa |
| 8 — Mensajería de confirmación y errores | ✅ Completa |
| 9 — Pruebas de extremo a extremo | ✅ Completa |
| 10 — Empaquetado y despliegue final | ✅ Completa |

## Comandos del bot (referencia rápida)

| Comando | Qué hace |
| --- | --- |
| `/start` | Conecta la cuenta de Google (primera vez). Si ya existe una cuenta conectada, no crea un Sheet nuevo. |
| `/reautorizar` | Reconecta el acceso a Google (ej. tras revocarlo) conservando el mismo Sheet. |
| `/deshacer` | Borra el último gasto registrado. |
| `/ayuda` | Muestra la lista de comandos disponibles. |
| *(cualquier otro texto)* | Se interpreta como un gasto a registrar. |
