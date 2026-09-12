# Fase C1 — Motor de clasificación con spaCy

## Objetivo
Construir el motor que clasifica un gasto por categoría usando el
diccionario personalizado del usuario (Fase B), aislado y probado, sin
tocar todavía `handler.py` (eso es la Fase C2).

## Archivo nuevo: `src/extraction/classifier.py`

### `classify(text: str, categories: dict) -> str | None`
Busca coincidencia exacta por lema entre las palabras del mensaje y las
palabras clave de cada categoría. Regresa el nombre de la categoría, o
`None` si no hay ninguna coincidencia.

### `learn(categories: dict, text: str, category: str) -> dict`
Agrega las palabras clave "aprendibles" (sustantivos/nombres propios) del
mensaje a una categoría. Crea la categoría si no existía. No persiste en
DynamoDB — eso es responsabilidad de quien la llame.

## Decisiones de diseño (validadas con el modelo real, no solo en teoría)

### 1. El texto SIEMPRE se pasa a minúsculas antes de procesarlo
**Problema encontrado:** el etiquetador gramatical de spaCy confunde
palabras con mayúscula inicial (como llegan casi todos los mensajes de
Telegram: "Almuerzo $15") con nombres propios. Ejemplo real probado:

| Entrada | Lema (mal) | Categoría gramatical (mal) |
| --- | --- | --- |
| `Almuerzo 15 pesos` | `Almuerzo` (sin cambios) | PROPN |
| `almuerzo 15 pesos` | `almuerzo` (correcto) | NOUN |

**Fix:** todo el texto se pasa por `.lower()` antes de dárselo a spaCy.

### 2. Al buscar coincidencias, NO se filtra por categoría gramatical
**Problema encontrado:** `es_core_news_sm` etiqueta "uber" como **verbo**
en vez de nombre propio — un error del modelo. Si `classify()` solo
considerara sustantivos/nombres propios, "uber" nunca se reconocería.

**Fix:** el lema que produce sigue siendo correcto (`uber`, sin cambios)
aunque la categoría gramatical esté mal. Como el matching es exacto (no
hay capa de "adivinar" de por medio), ser permisivo aquí no genera ruido
— así que `classify()` considera **todas** las palabras de contenido
(sin stopwords/puntuación/números), sin importar su categoría gramatical.

### 3. Al aprender, SÍ se filtra a solo sustantivos/nombres propios
A diferencia del punto 2: `learn()` sí filtra a `NOUN`/`PROPN`. Aquí sí
importa, porque de lo contrario verbos genéricos como "gastar" (presentes
en casi cualquier mensaje, sin importar la categoría) terminarían
aprendidos en todas las categorías por igual, sin aportar nada para
discriminar.

### 4. Se descartó la capa de matching semántico (vectores de palabras)

Se había planeado usar `es_core_news_md` específicamente por sus vectores
de palabras, para reconocer relaciones como "restaurante" ≈ "Comida" sin
haber visto esa palabra exacta antes. **Se probó con datos reales y no
funcionó de forma confiable:**

| Par de palabras | Similitud medida |
| --- | --- |
| pizza — comida | 0.62 (la más alta observada) |
| restaurante — comida | 0.52 |
| gasolina — transporte | 0.40 |
| gasolina — comida *(no relacionado)* | 0.34 |
| restaurante — transporte *(no relacionado)* | 0.31 |
| **netflix — entretenimiento** | **0.17** |

No existe un umbral que separe limpiamente los pares relacionados de los
no relacionados — y el caso más importante para un bot de gastos
(nombres de marcas: Netflix, Uber, Spotify...) es precisamente el que
peor representan estos vectores. Se decidió **no incluir esta capa**, al
menos por ahora — queda como posible mejora futura si se quiere invertir
tiempo en calibrarla mejor o probar otro enfoque.

### 5. Cambio de modelo: `es_core_news_md` → `es_core_news_sm`

Como consecuencia directa del punto 4 (ya no se usan los vectores), se
volvió a evaluar la elección del modelo:

| | `sm` | `md` |
| --- | --- | --- |
| Tiempo de carga (medido) | **1.17s** | 14.06s |
| Calidad de lematización para este caso | Igual | Igual |
| Vectores de palabras | No | Sí, pero ya no se usan |

14 segundos de carga en cada arranque en frío de Lambda era un costo real
de experiencia de usuario (con el timeout de 25s, se comía más de la
mitad del presupuesto solo cargando el modelo). Sin necesitar los
vectores, no había ninguna razón para seguir pagando ese costo. Se
actualizó `Dockerfile` para instalar `es_core_news_sm-3.8.0` (misma
convención de wheel fija que ya se usaba, ver
`docs/fases/fase-11-docker-ecr.md`).

## Pruebas
`tests/test_classifier.py` — 11 casos, usando el modelo real de spaCy
(no mockeado), incluyendo los dos casos "raros" documentados arriba
(mayúscula inicial, "uber" mal etiquetado) para que no se rompan
silenciosamente si algo cambia a futuro (ej. una actualización de
versión del modelo).

**Nota para correr las pruebas localmente:** además de
`requirements-dev.txt`, se necesita `spacy` y el modelo instalados
(mismos comandos que en el `Dockerfile`):
```bash
pip install spacy==3.8.14
pip install https://github.com/explosion/spacy-models/releases/download/es_core_news_sm-3.8.0/es_core_news_sm-3.8.0-py3-none-any.whl
```

## Pendiente para la Fase C2
- Conectar `classify()`/`learn()` al flujo real de `handle_expense_message`
  en `handler.py`.
- La pregunta única cuando `classify()` regresa `None` (cae en "Otros"),
  con el mecanismo de "gasto pendiente" en DynamoDB (timeout de 15-30
  min) y `/cancelar`.
