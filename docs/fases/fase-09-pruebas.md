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
- [ ] `/start` con un chat_id nuevo → llega el link de autorización.
- [ ] Autorizar en Google → el bot confirma que creó el Sheet, y el Sheet
      aparece en Drive con las columnas Fecha/Monto/Categoría/Descripción.
- [ ] `/start` de nuevo con el mismo chat_id (ya autorizado) → el bot
      avisa que ya existe una cuenta conectada y **no** crea un Sheet
      nuevo (verificar en Drive que sigue habiendo solo un archivo).

### Registro de gastos
- [ ] Mensaje con monto y categoría clara (ej. "Almuerzo $15") → se
      registra, aparece la fila en el Sheet, y el bot confirma con el
      monto y categoría correctos.
- [ ] Mensaje con monto pero sin palabra clave de categoría (ej. "Cosa
      rara 100") → se registra con categoría "Otros".
- [ ] Mensaje sin ningún número (ej. "hola") → el bot pide reformular, sin
      escribir nada en el Sheet.
- [ ] Mensaje de un chat_id que nunca hizo `/start` → el bot pide
      autorizar primero, sin intentar escribir en ningún Sheet.

### Deshacer
- [ ] `/deshacer` después de registrar un gasto → se borra la última fila
      y el bot confirma qué se borró.
- [ ] `/deshacer` sin ningún gasto registrado (Sheet solo con encabezado)
      → el bot avisa que no hay nada que deshacer, sin error.
- [ ] `/deshacer` en un registro de usuario viejo (sin `sheet_id`
      guardado) → se autocorrige solo, sin pedir reautorización.

### Revocación y reautorización
- [ ] Revocar el acceso del bot desde
      [myaccount.google.com/permissions](https://myaccount.google.com/permissions).
- [ ] Mandar un gasto después de revocar → el bot detecta el token
      inválido y pide `/reautorizar` (no un error genérico ni un
      `/start` que borraría el Sheet existente).
- [ ] `/reautorizar` → nuevo link, autorizar de nuevo → el bot confirma
      que reconectó la cuenta **usando el mismo Sheet** (verificar en
      Drive que sigue habiendo un solo archivo, con el histórico
      intacto).

### Resiliencia
- [ ] Provocar un error inesperado (ej. apagar temporalmente permisos de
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
