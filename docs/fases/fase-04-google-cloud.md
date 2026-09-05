# Fase 4 — Google Cloud y pantalla de consentimiento OAuth

## Objetivo
Tener un proyecto en Google Cloud con las APIs necesarias habilitadas y las
credenciales OAuth 2.0 que el bot usará para autorizar a cada usuario.

## Aclaración importante
**Ningún usuario final necesita cuenta de Google Cloud.** Solo el
desarrollador (dueño del proyecto) la necesita. Los usuarios finales solo
usan su cuenta de Google normal para autorizar al bot vía la pantalla de
consentimiento — no crean ni configuran nada.

## Pasos realizados

1. **Crear el proyecto**: console.cloud.google.com → selector de proyectos →
   "Proyecto nuevo" → nombre `telegram-expense-bot`.
2. **Habilitar APIs**: APIs y servicios → Biblioteca → habilitar
   **Google Sheets API** y **Google Drive API**.
   - Confirmado: estas APIs no requieren cuenta de facturación activa.
3. **Pantalla de consentimiento OAuth**: APIs y servicios → Pantalla de
   consentimiento de OAuth.
   - Tipo de usuario: **Externo**.
   - Scope agregado: únicamente `https://www.googleapis.com/auth/drive.file`
     (scope no sensible → no requiere verificación completa de seguridad
     CASA para publicar la app más adelante).
   - Usuarios de prueba agregados (hasta 100 permitidos mientras el estado
     de publicación sea "Prueba", sin necesidad de verificar la app).
4. **Credenciales OAuth**: APIs y servicios → Credenciales → Crear
   credenciales → ID de cliente de OAuth.
   - Tipo de aplicación: **Aplicación web**.
   - **URIs de redirección autorizados** (no "Orígenes de JavaScript" — ese
     campo no acepta rutas con `/`): se puso un placeholder inicial y luego
     se reemplazó por la Function URL real de Lambda + `/oauth/callback`.

## Problemas encontrados y aclaraciones

- **"Se requiere un prepago único de MXN 500"**: al intentar crear la
  cuenta de facturación / activar la prueba gratuita, Google pidió un
  prepago real (no solo una retención de verificación), específico para
  ciertos tipos de tarjeta en México. Es **reembolsable**. Como el proyecto
  no necesita facturación para Sheets/Drive/OAuth, se avanzó sin completar
  el pago cuando fue posible; en un caso se aceptó el diálogo porque no
  había otra opción visible, sin que se generara cargo real.
- **Error "Origen no válido: los URI no deben contener una ruta"**: la URL
  con `/oauth/callback` se había puesto en el campo equivocado
  ("Orígenes autorizados de JavaScript" en vez de "URIs de redirección
  autorizados"). Corregido usando el campo correcto.

## Resultado
- `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` guardados en `.env`.
- `GOOGLE_REDIRECT_URI` actualizado con la Function URL real una vez creada
  en la Fase 2.
