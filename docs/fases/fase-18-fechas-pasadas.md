# Fase D — Registrar gastos de fechas anteriores

## Objetivo
Poder registrar un gasto de un día distinto a hoy (`/ayer`, `/fecha`),
reutilizando exactamente el mismo motor de extracción/clasificación/pago
que un mensaje normal — solo cambia qué fecha se guarda en la fila.

## Bug real corregido de paso: el bot usaba UTC, no hora de México

Antes de esta fase, la fecha de "hoy" se calculaba con
`datetime.now(timezone.utc)`. Para un usuario en México (UTC-6), eso es
un bug real: a partir de las 6pm hora local, UTC ya es "mañana" — un
gasto registrado en la noche quedaba con la fecha del día siguiente en
el Sheet. Se corrigió usando `America/Mexico_City` consistentemente
(mismo huso horario que se usará para `/resumen` en la Fase E), vía el
módulo estándar `zoneinfo` de Python (sin dependencias extra).

**Detalle de infraestructura:** se agregó `tzdata==2026.4` a
`requirements.txt` explícitamente. `zoneinfo` necesita la base de datos
de zonas horarias IANA, que normalmente viene del sistema operativo
(`/usr/share/zoneinfo`) — pero no todas las imágenes mínimas de Docker
la incluyen. Instalar el paquete `tzdata` de PyPI elimina esa
dependencia del sistema operativo base, sin importar qué imagen se use.

## Archivo nuevo: `src/extraction/dates.py`

- `hoy_mexico() -> datetime` — fecha/hora actual en `America/Mexico_City`.
- `fecha_hoy_iso() -> str` — fecha de hoy en `"YYYY-MM-DD"`, para guardar
  en el Sheet. Reemplaza el cálculo en UTC que se usaba antes.
- `fecha_ayer_iso() -> str` — fecha de ayer, mismo formato.
- `parse_fecha_argumento(text) -> (fecha_iso | None, error | None)` —
  parsea `DD/MM/AAAA` (acepta con o sin ceros a la izquierda, ej. `3/9/2026`),
  valida que la fecha exista de verdad (ej. rechaza `31/02/2026`), y
  **rechaza fechas futuras** (es para gastos pasados, no para planear).

## Comandos nuevos

- **`/ayer <gasto>`** — ej. `/ayer Cena $200` → registra con la fecha de
  ayer (hora de México).
- **`/fecha DD/MM/AAAA <gasto>`** — ej. `/fecha 03/09/2026 Uber $80` →
  registra con esa fecha exacta.

Ambos reutilizan `_process_expense_text` (ver abajo) — el mismo motor de
extracción de monto, clasificación de categoría, y resolución de método
de pago que un mensaje normal, parametrizado por la fecha.

## Refactor: `_process_expense_text` como núcleo compartido

`handle_expense_message` (mensaje normal) y los nuevos `handle_ayer`/
`handle_fecha` ahora comparten el mismo núcleo:
```
_process_expense_text(chat_id, user, text, fecha)
  -> extract_expense (monto)
  -> classify (categoría)
  -> _resolve_payment_and_finish(..., fecha)
       -> _finish_registering_expense(..., fecha)
```
Cada uno solo decide qué `fecha` pasar: `fecha_hoy_iso()` para un
mensaje normal, `fecha_ayer_iso()` para `/ayer`, o el resultado de
`parse_fecha_argumento` para `/fecha`.

## El detalle más delicado: la fecha debe sobrevivir las preguntas pendientes

Si `/ayer Veterinario para mi mascota $300` no matchea ninguna
categoría, el bot pregunta — y la respuesta puede a su vez disparar la
pregunta de método de pago (Fase C3). La fecha de "ayer" debe seguir
siendo la correcta al final de **toda** esa cadena, no solo en el primer
mensaje. Por eso:
- `pending_expense` (DynamoDB) ahora incluye un campo `fecha` opcional.
- `_resolve_pending_step` lo recupera (`pending.get("fecha") or
  fecha_hoy_iso()`, con compatibilidad hacia atrás para pendientes de
  antes de esta fase) y lo pasa a cada siguiente paso.

Probado explícitamente en `test_fecha_especifica_con_cadena_de_dos_preguntas_conserva_la_fecha`
— el caso más exigente: fecha específica + categoría desconocida + sin
default de pago, dos preguntas en secuencia, la fecha sobrevive ambas.

## Mismo cuidado en el reintento tras `/reautorizar` (Fase C4)

`pending_retries` también gana un campo `fecha`. Si un gasto de `/ayer`
falla por token inválido, y el usuario reautoriza *dos días después*, el
reintento debe registrar el gasto con la fecha de **ayer respecto al
momento original**, no con "hoy" del día en que por fin reautorizó.
Probado en `test_reintento_tras_reautorizar_usa_la_fecha_original_no_la_de_hoy`.

## Pruebas
- `tests/test_dates.py` — 10 pruebas del parseo/validación de fechas
  (puras), incluyendo una prueba con `unittest.mock` que reproduce
  explícitamente el bug de UTC (simula las 11pm hora de México, que ya
  serían las 5am del día siguiente en UTC, y confirma que sigue
  reportando el día correcto).
- `tests/test_dates_flow.py` — 9 pruebas de integración con `moto`:
  `/ayer`, `/fecha` con fecha válida/inválida/futura, uso incorrecto de
  ambos comandos, y los dos escenarios más delicados ya mencionados
  (cadena de preguntas y reintento con fecha correcta).
