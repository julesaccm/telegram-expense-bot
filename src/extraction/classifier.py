"""
Motor de clasificación de categorías (Fase C) usando spaCy: lematización
y análisis gramatical para extraer palabras clave de un mensaje, y
matching exacto por lema contra el diccionario de categorías del usuario
(Fase B, `categories` en DynamoDB).

Decisiones de diseño validadas empíricamente (ver
docs/fases/fase-13-clasificacion-spacy.md para el detalle y los datos):

- El texto SIEMPRE se pasa a minúsculas antes de procesarlo con spaCy.
  Sin esto, el etiquetador gramatical confunde palabras al inicio de
  oración (con mayúscula inicial, como llegan casi todos los mensajes de
  Telegram) con nombres propios, arruinando la lematización.
- Al BUSCAR coincidencias (`classify`), se consideran todas las palabras
  de contenido (sin stopwords/puntuación/números), sin filtrar por
  categoría gramatical. Esto es a propósito: el modelo "sm" a veces
  etiqueta mal ciertas palabras (ej. "uber" como verbo en vez de nombre
  propio), pero el LEMA que produce sigue siendo correcto/útil —
  filtrar por categoría gramatical en este paso solo perdía matches
  válidos sin ganar nada, porque el matching ya es exacto (no hay riesgo
  de "ruido" por ser permisivos aquí).
- Al APRENDER (`learn`), sí se filtra a solo sustantivos y nombres
  propios (NOUN/PROPN). Aquí sí importa: no queremos que verbos
  genéricos como "gastar" (presentes en casi cualquier mensaje de gasto,
  sin importar la categoría) terminen "aprendidos" en todas las
  categorías por igual, lo cual no ayudaría a discriminar nada.
- NO hay capa de matching semántico por vectores de palabras. Se probó
  con es_core_news_md y los resultados fueron pobres e inconsistentes
  (ej. "netflix"-"entretenimiento" con similitud casi nula), así que se
  descartó en favor de solo coincidencia exacta + la pregunta única que
  enseña la palabra al instante (ver Fase C2).
"""

import spacy

_MODEL_NAME = "es_core_news_sm"
_nlp = None

_CONTENT_POS_EXCLUDE = {"PUNCT", "SPACE", "NUM", "SYM", "X"}
# NOUN/PROPN/ADJ: el etiquetador de "sm" no es perfectamente confiable en
# frases cortas e informales (entrenado con texto formal) — se probó con
# mensajes reales y palabras claramente útiles como "veterinario" salen
# etiquetadas como ADJ en vez de NOUN. Se amplía a propósito para no
# perder esos casos, mientras se sigue excluyendo VERB (para no aprender
# "gastar"/"pagar", presentes en casi cualquier mensaje sin importar la
# categoría).
_LEARNABLE_POS = {"NOUN", "PROPN", "ADJ"}


def _get_nlp():
    """Carga el modelo de spaCy una sola vez (lazy), se reutiliza entre llamadas."""
    global _nlp
    if _nlp is None:
        _nlp = spacy.load(_MODEL_NAME)
    return _nlp


def _candidate_lemmas(text: str) -> list[str]:
    """
    Todas las palabras de contenido del mensaje (lema, en minúsculas, sin
    duplicados, sin stopwords/puntuación/números/símbolos), sin filtrar
    por categoría gramatical. Usado para BUSCAR coincidencias.
    """
    doc = _get_nlp()(text.lower())
    lemmas = []
    seen = set()
    for token in doc:
        if token.is_stop or token.is_punct or token.is_space or token.like_num:
            continue
        if not token.is_alpha:
            # Filtro robusto contra símbolos (ej. "$") que el etiquetador
            # a veces clasifica mal como NOUN/PROPN en vez de PUNCT/SYM —
            # probado con mensajes reales, ver docs/fases/fase-14-*.md.
            continue
        if token.pos_ in _CONTENT_POS_EXCLUDE:
            continue
        lemma = token.lemma_.lower().strip()
        if lemma and lemma not in seen:
            seen.add(lemma)
            lemmas.append(lemma)
    return lemmas


def _learnable_lemmas(text: str) -> list[str]:
    """
    Sustantivos, nombres propios y adjetivos del mensaje (lema, en
    minúsculas, sin duplicados, sin símbolos). Usado para APRENDER nuevas
    palabras clave — excluye VERB a propósito (para no aprender
    "gastar"/"pagar", presentes en casi cualquier mensaje sin importar la
    categoría).
    """
    doc = _get_nlp()(text.lower())
    lemmas = []
    seen = set()
    for token in doc:
        if token.pos_ not in _LEARNABLE_POS:
            continue
        if token.is_stop or token.is_punct or token.like_num:
            continue
        if not token.is_alpha:
            continue
        lemma = token.lemma_.lower().strip()
        if lemma and lemma not in seen:
            seen.add(lemma)
            lemmas.append(lemma)
    return lemmas


def classify(text: str, categories: dict) -> str | None:
    """
    Busca la categoría cuyo diccionario de palabras clave tenga una
    coincidencia exacta (por lema) con alguna palabra del mensaje.

    Regresa el nombre de la categoría, o None si no hay ninguna
    coincidencia (el caller debe entonces preguntar — ver Fase C2).
    """
    lemmas = _candidate_lemmas(text)
    if not lemmas:
        return None

    for lemma in lemmas:
        for category, keywords in categories.items():
            if lemma in keywords:
                return category

    return None


def learn(categories: dict, text: str, category: str) -> dict:
    """
    Agrega las palabras clave "aprendibles" (sustantivos/nombres propios)
    de `text` a `category` dentro de `categories`. Crea la categoría si
    no existía. Modifica `categories` in-place y también lo regresa, por
    conveniencia. No persiste en DynamoDB — eso es responsabilidad del
    caller (ver `storage.dynamo_client.save_categories`).
    """
    if category not in categories:
        categories[category] = []

    existing = set(categories[category])
    for lemma in _learnable_lemmas(text):
        if lemma not in existing:
            categories[category].append(lemma)
            existing.add(lemma)

    return categories


def unlearn(categories: dict, text: str, category: str) -> dict:
    """
    Quita las palabras clave "aprendibles" de `text` de `category` (si
    estaban ahí). Usado por `/corregir` (Fase C4) para deshacer un
    aprendizaje incorrecto: si el bot clasificó mal un gasto y el usuario
    lo corrige, las palabras que se habían aprendido en la categoría
    incorrecta se quitan de ahí (y normalmente se enseñan a la correcta
    con `learn`, en el mismo flujo de corrección).

    No falla si la categoría no existe o si alguna palabra nunca se había
    aprendido ahí — simplemente no hace nada en esos casos. Modifica
    `categories` in-place y también lo regresa, por conveniencia. No
    persiste en DynamoDB — eso es responsabilidad del caller.
    """
    if category not in categories:
        return categories

    to_remove = set(_learnable_lemmas(text))
    categories[category] = [kw for kw in categories[category] if kw not in to_remove]

    return categories
