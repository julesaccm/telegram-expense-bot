# `src/extraction/classifier.py`

Motor de clasificación de categorías (Fase C1) usando spaCy. Ver
`docs/fases/fase-13-clasificacion-spacy.md` para el detalle de las
decisiones de diseño y los datos reales que las respaldan — este archivo
es solo la referencia rápida de la API.

## Funciones públicas

### `classify(text: str, categories: dict) -> str | None`
Busca coincidencia exacta por lema entre las palabras del mensaje
(TODAS las palabras de contenido, sin filtrar por categoría gramatical —
a propósito, ver Fase C1) y las palabras clave de `categories`
(`{categoria: [palabras_clave]}`, formato de la Fase B). Regresa el
nombre de la categoría encontrada, o `None`.

### `learn(categories: dict, text: str, category: str) -> dict`
Agrega las palabras clave aprendibles del mensaje (sustantivos, nombres
propios, y adjetivos — ver "Ajustes" abajo) a `category` dentro de
`categories`. Crea la categoría si no existía. Modifica el diccionario
recibido in-place y también lo regresa. **No persiste en DynamoDB** —
quien llame a esta función debe guardar el resultado con
`storage.dynamo_client.save_categories`.

### `unlearn(categories: dict, text: str, category: str) -> dict`
Inverso de `learn` (Fase C4): quita las palabras clave aprendibles del
mensaje de `category`, si estaban ahí. No falla si la categoría no
existe o si las palabras nunca se habían aprendido — simplemente no hace
nada en esos casos. Usado por `/corregir` para deshacer un aprendizaje
incorrecto antes de enseñarlo en la categoría correcta.

## Funciones internas
- `_get_nlp()` — carga el modelo de spaCy (`es_core_news_sm`) de forma
  perezosa (lazy), una sola vez por proceso.
- `_candidate_lemmas(text)` — todas las palabras de contenido del
  mensaje (con filtro `is_alpha`), usado por `classify`.
- `_learnable_lemmas(text)` — sustantivos/nombres propios/adjetivos (con
  filtro `is_alpha`), usado por `learn`.

## Ajustes hechos tras probar con mensajes reales (Fase C2)
- **Filtro `is_alpha`** en ambas funciones internas: sin esto, símbolos
  como `$` a veces se aprendían como palabra clave porque el etiquetador
  de spaCy los clasificaba mal como `NOUN`/`PROPN`.
- **`_LEARNABLE_POS` incluye `ADJ`** además de `NOUN`/`PROPN`: palabras
  como "veterinario" salían etiquetadas como adjetivo (no sustantivo) en
  frases cortas e informales, y se perdían si no se ampliaba el filtro.
  `VERB` se sigue excluyendo a propósito (para no aprender
  "gastar"/"pagar").

Ver `docs/fases/fase-14-clasificacion-flujo.md` para el detalle completo
con los mensajes de prueba exactos que revelaron estos casos.

## Dependencias
`spacy==3.8.14` + el modelo `es_core_news_sm` (instalado en el
`Dockerfile` desde una URL de wheel fija, ver
`docs/fases/fase-11-docker-ecr.md`).

## Rendimiento
Carga del modelo: ~1.2s (medido), ocurre una sola vez por contenedor de
Lambda (arranque en frío), se reutiliza en invocaciones posteriores del
mismo contenedor gracias al lazy-loading de `_get_nlp()`.
