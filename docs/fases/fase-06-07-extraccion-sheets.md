# Fase 6 y 7 — Motor de extracción y escritura en Google Sheets

## Objetivo
Interpretar el gasto que el usuario manda en lenguaje natural y guardarlo
en su Google Sheet.

## Estrategia de extracción (`src/extraction/parser.py`)

1. **Reglas/regex** (siempre se intentan primero, sin costo):
   - Busca un número en el texto (con o sin `$`, con decimales).
   - Adivina la categoría por palabras clave (`Comida`, `Transporte`,
     `Entretenimiento`, `Salud`, `Servicios`; si no matchea nada, usa
     `Otros`).
2. **Respaldo LLM (opcional):** solo se usa si las reglas **no** encontraron
   un monto.

## ⚠️ Comportamiento del flag `LLM_FALLBACK_ENABLED`

**Confirmado y reforzado explícitamente:** el respaldo LLM **nunca** se
activa a menos que la variable de entorno `LLM_FALLBACK_ENABLED` esté
configurada manualmente en Lambda con el valor exacto `"true"`.

- Default si la variable no existe: `"false"` → LLM apagado.
- Si `LLM_API_KEY` está configurada pero `LLM_FALLBACK_ENABLED` no está en
  `"true"` → LLM sigue apagado (tener la llave no lo activa por sí sola).
- Cada vez que las reglas fallan, la función registra en CloudWatch Logs
  cuál fue la decisión tomada y por qué (ver `print()` en
  `extract_expense`), para poder auditarlo fácilmente.

Esto existe para poder controlar el costo variable por mensaje del LLM sin
tocar código ni redesplegar nada — solo cambiando esa variable de entorno.

### Cómo activarlo (cuando se decida usarlo)
En Lambda → Configuración → Variables de entorno:
```
LLM_FALLBACK_ENABLED=true
LLM_API_KEY=<tu llave de la API de Anthropic>
LLM_MODEL=claude-haiku-4-5-20251001   # opcional, este es el default
```

## Escritura en Sheets (Fase 7, integrada en `handler.py`)

Cuando `extract_expense` logra interpretar un gasto:
1. Se busca al usuario en DynamoDB (`storage.dynamo_client.get_user`). Si
   no existe (nunca hizo `/start`), se le pide autorizar primero.
2. Se descifra su `refresh_token` (`oauth.encryption.decrypt`) y se
   refresca el `access_token` (`oauth.google_oauth.refresh_access_token`).
3. Se agrega la fila `[fecha, monto, categoría, descripción]` al Sheet del
   usuario (`sheets.sheets_client.append_expense_row`).
4. Se confirma al usuario por Telegram con el monto y categoría
   detectados.

## Manejo de errores agregado
- Si el usuario no ha autorizado (`/start` nunca ejecutado) → mensaje
  pidiendo `/start`.
- Si no se pudo extraer un monto del mensaje → mensaje pidiendo
  reformular, con un ejemplo.
- Si el refresh token ya no es válido (usuario revocó el acceso desde
  Google) → mensaje pidiendo `/start` de nuevo.
- Si falla la escritura en Sheets → mensaje genérico pidiendo reintentar.

## Comando `/deshacer`

Borra el último gasto registrado (la última fila de datos del Sheet, sin
tocar el encabezado).

- Usa `sheets.sheets_client.delete_last_row`, que lee la última fila antes
  de borrarla (para poder confirmarle al usuario qué se deshizo) y luego
  ejecuta un `batchUpdate` con `deleteDimension` sobre esa fila.
- Requiere el `sheet_id` interno de la pestaña "Gastos" (distinto del
  `spreadsheet_id`). Se captura y guarda en DynamoDB al momento de crear
  el Sheet (`create_expense_sheet` ahora regresa `(spreadsheet_id,
  sheet_id)`).
- **Usuarios creados antes de este cambio** no tienen `sheet_id` guardado
  en su registro de DynamoDB — el código usa `0` como default, que es el
  id que Google asigna a la primera (y única) pestaña de un spreadsheet
  recién creado, así que debería funcionar igual para ellos sin necesidad
  de volver a autorizar.
- Si no hay ningún gasto registrado (solo el encabezado), el bot avisa que
  no hay nada que deshacer en vez de fallar.

### Limitación conocida
Solo deshace el **último** gasto, uno a la vez. No hay historial de
deshacer múltiple ni "rehacer". Para borrar un gasto que no es el último,
la opción sigue siendo editar el Sheet directamente (es el Drive del
propio usuario).
