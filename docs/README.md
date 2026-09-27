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

## Mejoras post-MVP

Ver `docs/fases/fase-11-plan-mejoras-post-mvp.md` para el plan completo y
las decisiones de diseño validadas.

| Fase | Estado |
| --- | --- |
| A — Migración de despliegue a Docker/ECR | ✅ Completa |
| B — Categorías personalizadas por usuario (`/categorias`) | ✅ Completa |
| C — Clasificación con spaCy + método de pago + `/corregir` | ✅ Completa |
| D — Registrar gastos de fechas anteriores (`/ayer`, `/fecha`) | ✅ Completa |
| E — Resumen de gastos (`/resumen`) | ✅ Completa |
| F — Botones inline (Telegram) además de comandos de texto | 🚧 En progreso (F1–F4 y F6 completas, falta F5, ver abajo) |

### Subfases de la Fase C

| Subfase | Estado |
| --- | --- |
| C1 — Motor de clasificación con spaCy (aislado, sin tocar handler.py) | ✅ Completa |
| C2 — Integrar al flujo de registro (pregunta única, aprendizaje, `/cancelar`, timeout) | ✅ Completa |
| C3 — Método de pago + columna nueva en el Sheet + migración de esquema | ✅ Completa |
| C4 — `/corregir` + reintento automático tras `/reautorizar` | ✅ Completa |

### Subfases de la Fase F (ver `docs/fases/fase-20-botones-inline.md`)

| Subfase | Estado |
| --- | --- |
| F1 — Infraestructura de botones (teclados, `callback_query`) | ✅ Completa |
| F2 — Menú principal (`/start`, `/ayuda`) | ✅ Completa |
| F3 — Submenús de Resumen, Pago y Corregir | ✅ Completa |
| F4 — Botones en las preguntas pendientes (categoría / método de pago) | ✅ Completa |
| F6 — Menú persistente de Telegram (`setMyCommands`) + limpieza | ✅ Completa |
| F5 — Gestión de categorías por botón | ⏳ Pendiente (a propósito, se dejó para el final) |

## Comandos del bot (referencia rápida)

Desde la Fase F, casi todo lo de esta tabla también se puede hacer por
**botones inline** (menú que aparece con `/start` o `/ayuda`) — ambos
caminos llaman a la misma lógica interna. El detalle de qué está resuelto
por botón está en `docs/fases/fase-20-botones-inline.md`.

| Comando | Qué hace |
| --- | --- |
| `/start` | Conecta la cuenta de Google (primera vez). Si ya existe una cuenta conectada, no crea un Sheet nuevo. |
| `/reautorizar` | Reconecta el acceso a Google (ej. tras revocarlo) conservando el mismo Sheet. |
| `/deshacer` | Borra el último gasto registrado. |
| `/categorias` | Ver o administrar tus categorías personalizadas (listar, agregar, eliminar, renombrar). |
| `/pago` | Ver o configurar tu método de pago por default (Efectivo/Tarjeta). |
| `/corregir` | Corrige la categoría o método de pago del último gasto: `/corregir categoria <nueva>` o `/corregir pago <efectivo\|tarjeta>`. |
| `/ayer <gasto>` | Registra un gasto con la fecha de ayer. |
| `/fecha DD/MM/AAAA <gasto>` | Registra un gasto con una fecha específica (no futura). |
| `/resumen semana\|mes\|año` | Desglose de tus gastos por categoría y método de pago del periodo. |
| `/cancelar` | Cancela un gasto que quedó a medias esperando que aclares la categoría o el método de pago. |
| `/ayuda` | Muestra la lista de comandos disponibles (y, desde la Fase F, el menú de botones). |
| *(cualquier otro texto)* | Se interpreta como un gasto a registrar (o como respuesta a una pregunta pendiente, si hay una — por texto o por botón desde la Fase F4). Clasificación automática con spaCy y detección de método de pago: pregunta solo cuando hace falta, y aprende/recuerda para la próxima. |
