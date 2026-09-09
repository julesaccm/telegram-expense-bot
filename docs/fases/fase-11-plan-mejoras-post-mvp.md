# Plan de mejoras post-MVP (draft)

> Este es un draft generado en la sesión de planeación. Siéntete libre de
> ajustarlo, recortarlo o reescribirlo — es solo para no perder el
> contexto de las decisiones ya tomadas.

## Motivación

Con el MVP en producción y probado, tres áreas de mejora surgieron del
uso real:
1. No hay forma de ver un resumen de gastos por periodo.
2. Las categorías son fijas y genéricas — no se adaptan a cómo cada
   usuario piensa sus propios gastos.
3. No se distingue el método de pago (efectivo/tarjeta).

En el camino se identificó una cuarta necesidad real (registrar gastos de
días anteriores) y una mejora de infraestructura pendiente (migrar de
`.zip` a imagen de contenedor, para eliminar de raíz los bugs de
arquitectura arm64/x86_64 que ya se repitieron dos veces).

## Fase A — Migración de despliegue a Docker/ECR
Ver `docs/fases/fase-11-docker-ecr.md` para el detalle completo. Se hace
primero porque es la base de infraestructura sobre la que se construye
todo lo demás.

## Fase B — Categorías personalizadas por usuario

- Diccionario `{categoría: [palabras_clave]}` por usuario, guardado en el
  mismo registro de DynamoDB del usuario (no en S3 — el costo adicional
  de DynamoDB por esto es de fracciones de centavo al mes, y evita meter
  un servicio nuevo con permisos y latencia extra).
- Seed inicial: al hacer `/start`, se precarga un set default de
  categorías/palabras clave (el que ya existía en el MVP: Comida,
  Transporte, Entretenimiento, Salud, Servicios, Otros), editable después.
- Comando `/categorias`:
  - `/categorias` — lista las categorías actuales.
  - `/categorias agregar <nombre>`
  - `/categorias eliminar <nombre>` (no borra el historial ya registrado
    en el Sheet, solo deja de sugerirse a futuro).
  - `/categorias renombrar <vieja> <nueva>` (el historial en el Sheet
    conserva el nombre viejo, no se reescriben filas pasadas).
  - No se puede eliminar la última categoría restante.
- **Migración de usuarios existentes** (aplica al desarrollador, único
  usuario por ahora): al intentar registrar un gasto sin categorías
  configuradas, el bot avisa del cambio, precarga el set default, y pide
  confirmar/editar con `/categorias` antes de continuar.

## Fase C — Clasificación automática + método de pago + `/corregir`

### Filosofía (importante, fue una decisión explícita)
**No** se usa un LLM para clasificar (se evita depender de algo "premium"
cuando una solución casera con Python puede ser suficientemente robusta).
Se usa **spaCy** (`es_core_news_md`) para el análisis lingüístico —
lematización, identificación gramatical de sustantivos, y vectores de
palabras para matching semántico — combinado con un diccionario de
palabras clave por categoría que vive en DynamoDB (Fase B). Sigue siendo
una librería open-source que corre localmente en el propio contenedor,
sin llamadas a servicios externos ni costo variable por uso — cumple la
misma filosofía de "casero, no premium", solo que con mejores
herramientas lingüísticas que un filtro manual de palabras vacías.

### Cómo funciona
1. El bot procesa el mensaje con spaCy: identifica sustantivos y nombres
   propios gramaticalmente (no una lista de palabras a excluir hecha a
   mano), y los normaliza a su lema (ej. "almuerzos", "almorzando" →
   misma raíz). Esto hace que aprender una palabra una vez cubra sus
   variantes automáticamente.
2. Busca esas palabras (por lema exacto) en el diccionario de categorías
   del usuario (Fase B). Si encuentra coincidencia → **registra el gasto
   de inmediato, en un solo mensaje**, sin preguntar nada.
3. Si no hay coincidencia exacta, antes de preguntar, se intenta un
   **matching semántico** usando los vectores de palabras de
   `es_core_news_md`: si alguna palabra del mensaje es lo suficientemente
   "parecida" (similitud de vectores) a una palabra ya conocida en alguna
   categoría, se usa esa categoría — permite reconocer, por ejemplo, que
   "restaurante" se relaciona con "Comida" aunque nunca se haya usado esa
   palabra exacta antes. El umbral de similitud exacto se afina durante
   la implementación con datos reales de uso.
4. Si ni el match exacto ni el semántico encuentran nada (cae en
   "Otros") → pregunta la categoría **una sola vez**. La respuesta:
   - Si es una categoría que ya existe → se usa.
   - Si es una categoría nueva → se crea automáticamente.
   - Las palabras clave del mensaje se guardan asociadas a esa categoría,
     de inmediato (no requiere confirmarlo varias veces — una sola
     aclaración ya enseña la palabra permanentemente).
5. **Método de pago con la misma filosofía**: si el mensaje menciona
   explícitamente "efectivo", "tarjeta", "cash", "crédito", "débito",
   etc. → se usa eso sin preguntar. Si no lo menciona → se usa un default
   configurable por el usuario. (Nota: la opción de método de pago en sí
   es fija — solo Efectivo o Tarjeta — no personalizable como las
   categorías.)

### Comando `/corregir` (red de seguridad)
- `/corregir categoria <nueva>` — corrige la categoría del **último**
  gasto registrado. Si la categoría no existe, se crea (mismo
  comportamiento que en el registro normal).
- `/corregir pago <efectivo|tarjeta>` — corrige el método de pago del
  último gasto. Rechaza valores que no sean esos dos.
- Al corregir, se **ajusta también el aprendizaje**: se le resta la
  palabra a la categoría incorrecta y se le suma a la correcta, para que
  el error no se repita.

### Cambios al Sheet
- Columna nueva: "Método de pago" (5ta columna, después de Descripción).

### Manejo de errores nuevo
- Si falla el guardado en Sheets por token de Google inválido/revocado
  **después** de ya tener categoría y método de pago resueltos: se
  guardan esos datos temporalmente y se reintenta automáticamente el
  guardado en cuanto el usuario haga `/reautorizar` — no tiene que volver
  a escribir el gasto completo.

## Fase D — Registrar gastos de fechas anteriores

- `/ayer <gasto>` — registra con la fecha de ayer.
- `/fecha DD/MM/AAAA <gasto>` — registra con una fecha específica.
- Ambos reutilizan el mismo motor de clasificación que un mensaje normal.
- **Se rechazan fechas futuras** (es para registrar gastos pasados, no
  planear).

## Fase E — `/resumen`

- `/resumen semana` / `/resumen mes` / `/resumen año` (o `/resumen` a
  secas preguntando el periodo).
- Zona horaria: **America/Mexico_City** (no UTC), para que "esta semana"
  corresponda a la semana real del usuario.
- Lee las filas del Sheet del usuario, filtra por rango de fechas, suma
  por categoría (y de paso, por método de pago, ya que estará
  disponible).
- Si no hay gastos en el periodo, avisa en vez de fallar.
- Nota para el usuario: si una categoría fue renombrada/eliminada después
  de usarse, el resumen agrupa por el nombre que estaba guardado en cada
  fila histórica, no por el estado actual de `/categorias`.

## Decisiones de diseño ya validadas (para no reabrir la discusión)

- Mensaje ambiguo mientras hay una pregunta pendiente (ej. categoría) →
  siempre se interpreta como respuesta a esa pregunta; si no calza, se le
  avisa y se repite la pregunta.
- Un "gasto pendiente" sin respuesta expira solo después de 15-30 minutos.
- DynamoDB (no S3) para el diccionario de categorías — el costo es
  idéntico en la práctica, y evita complejidad/latencia extra.
