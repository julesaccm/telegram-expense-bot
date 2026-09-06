# Fase 9 — Pruebas de extremo a extremo

## Pruebas automatizadas

Cubren la lógica que no depende de AWS/Google/Telegram reales: el motor de
extracción (reglas) y el cifrado del refresh token.

### Cómo correrlas
```bash
pip install -r requirements-dev.txt --break-system-packages   # solo la primera vez

# Linux / Mac
PYTHONPATH=src pytest tests/ -v

# Windows PowerShell
$env:PYTHONPATH="src"; pytest tests/ -v
```

### Qué cubren
- `tests/test_parser.py` — extracción de monto (con `$`, con "pesos", con
  coma decimal), asignación de categoría por palabras clave, categoría
  por defecto ("Otros"), y que el respaldo LLM **no** se dispare cuando
  `LLM_FALLBACK_ENABLED` no está en `"true"`.
- `tests/test_encryption.py` — que cifrar y descifrar el refresh token
  regresa el valor original, y que Fernet usa un nonce aleatorio (mismo
  texto cifrado dos veces da resultados distintos, ambos descifrables).

### Qué NO cubren (requieren servicios reales)
El flujo de OAuth, la escritura en Google Sheets, y el envío/recepción de
mensajes de Telegram dependen de servicios externos reales y credenciales
válidas — no se mockean automáticamente en este proyecto. Se validan de
forma manual con la checklist de abajo.

## Checklist de pruebas manuales end-to-end

Marcar cada uno contra el bot desplegado real.

### Flujo de autorización
- [x] `/start` con un chat_id nuevo → llega el link de autorización.
- [x] Autorizar en Google → el bot confirma que creó el Sheet, y el Sheet
      aparece en Drive con las columnas Fecha/Monto/Categoría/Descripción.
- [x] `/start` de nuevo con el mismo chat_id (ya autorizado) → el bot
      avisa que ya existe una cuenta conectada y **no** crea un Sheet
      nuevo (verificar en Drive que sigue habiendo solo un archivo).

### Registro de gastos
- [x] Mensaje con monto y categoría clara (ej. "Almuerzo $15") → se
      registra, aparece la fila en el Sheet, y el bot confirma con el
      monto y categoría correctos.
- [x] Mensaje con monto pero sin palabra clave de categoría (ej. "Cosa
      rara 100") → se registra con categoría "Otros".
- [x] Mensaje sin ningún número (ej. "hola") → el bot pide reformular, sin
      escribir nada en el Sheet.
- [x] Mensaje de un chat_id que nunca hizo `/start` → el bot pide
      autorizar primero, sin intentar escribir en ningún Sheet.

### Deshacer
- [x] `/deshacer` después de registrar un gasto → se borra la última fila
      y el bot confirma qué se borró.
- [x] `/deshacer` sin ningún gasto registrado (Sheet solo con encabezado)
      → el bot avisa que no hay nada que deshacer, sin error.
- [x] `/deshacer` en un registro de usuario viejo (sin `sheet_id`
      guardado) → se autocorrige solo, sin pedir reautorización.
      **Validado con un caso real** durante el desarrollo (no una prueba
      dirigida): el propio registro del desarrollador carecía de
      `sheet_id` al momento de implementar `/deshacer`, y la
      autocorrección funcionó en producción sin necesitar reautorización.

### Revocación y reautorización
- [x] Revocar el acceso del bot desde
      [myaccount.google.com/permissions](https://myaccount.google.com/permissions).
- [x] Mandar un gasto después de revocar → el bot detecta el token
      inválido y pide `/reautorizar` (no un error genérico ni un
      `/start` que borraría el Sheet existente).
- [x] `/reautorizar` → nuevo link, autorizar de nuevo → el bot confirma
      que reconectó la cuenta **usando el mismo Sheet** (verificar en
      Drive que sigue habiendo un solo archivo, con el histórico
      intacto).

### Resiliencia
- [x] Provocar un error inesperado (ej. apagar temporalmente permisos de
      DynamoDB en el rol IAM) y mandar un gasto → el bot responde con un
      mensaje de error genérico, sin quedar el chat "colgado", y el log
      del error aparece en CloudWatch. Confirmar que Telegram no reintenta
      infinitamente (porque siempre respondemos 200).

### Respaldo LLM (si se activa)
- [ ] Con `LLM_FALLBACK_ENABLED=false` (default): mensaje ambiguo sin
      monto claro → el bot pide reformular, **sin** llamar al LLM
      (confirmar en CloudWatch Logs que se ve el mensaje "No se llama al
      LLM").
- [ ] Cambiar a `LLM_FALLBACK_ENABLED=true` con `LLM_API_KEY` válida:
      mismo mensaje ambiguo → esta vez el LLM logra interpretarlo (o
      confirma que tampoco pudo, pero sí se ve el log "usando respaldo
      LLM").
- [ ] Volver a `LLM_FALLBACK_ENABLED=false` → confirmar que vuelve a
      comportarse como antes.

## Incidente real detectado durante las pruebas manuales

**Contexto:** al probar resiliencia, se configuró intencionalmente mal
`DYNAMODB_TABLE_NAME` para confirmar que el bot no se quedara "colgado"
(correcto: solo generó un registro de error en CloudWatch, sin fallar
silenciosamente). Al corregir la variable y volver a probar un registro de
gasto real, apareció un error nuevo:

```
Error escribiendo en Sheets: HTTP Error 503: Service Unavailable
```

**Diagnóstico:** se descartó que fuera un contenedor de Lambda "caliente"
reusando el nombre de tabla incorrecto en memoria (hipótesis inicial,
razonable dado que `TABLE_NAME` se lee una sola vez al cargar el módulo).
El log confirmó que el error viene de la propia API de Google Sheets — un
**503 transitorio**, no relacionado con la prueba de DynamoDB
(coincidencia de tiempo). Este tipo de error ocasional de Google es
esperable, especialmente con pruebas rápidas y repetidas.

**Solución implementada:** se agregó `src/common/http_client.py`, un
helper de reintentos con backoff exponencial (hasta 3 reintentos: 0.5s,
1s, 2s) para errores transitorios (`429`, `500`, `502`, `503`, `504`) en
**todas** las llamadas HTTP a Google (`oauth/google_oauth.py` y
`sheets/sheets_client.py`). Los errores del cliente (401/403/404, que no
se arreglan reintentando) siguen fallando de inmediato, sin desperdiciar
tiempo. Cubierto con pruebas automatizadas en `tests/test_http_client.py`
que simulan exactamente este incidente.

**Ajuste relacionado:** el timeout de Lambda se subió a 25s (antes 15s)
para dejar margen a los reintentos sin que la función corte la ejecución
a la mitad.
