# Fix — `click` faltaba como dependencia explícita de spaCy

## Síntoma
Al instalar `requirements.txt` desde cero (venv limpio) y correr las
pruebas, falla la importación de `spacy` con:
```
ModuleNotFoundError: No module named 'click'
```

## Causa raíz
`spacy==3.8.14` depende de `typer`, y `typer` usa `click` internamente
(el propio `spacy/cli/_util.py` hace `from click import NoSuchOption`).
Sin embargo, **la metadata de `typer` 0.27.x no declara `click` como
dependencia obligatoria de forma que `pip` lo instale automáticamente**
— es una inconsistencia real de esa cadena de paquetes, no un error de
configuración local.

**Confirmado de forma reproducible:** instalar `spacy==3.8.14` en un
venv completamente limpio, sin nada más instalado, no trae `click`, y el
`import spacy` falla exactamente con este error.

## Fix
Se agregó `click==8.3.1` explícitamente a `requirements.txt`. Probado en
un venv limpio (sin caché, sin nada preinstalado):
```bash
python -m venv venv_test
venv_test/bin/pip install -r requirements.txt
venv_test/bin/python -c "import spacy; print(spacy.__version__)"
# -> spacy 3.8.14, sin error
```
También se re-confirmó que el motor de clasificación completo
(`extraction.classifier.classify`/`learn`) funciona de punta a punta en
ese mismo venv limpio, con el modelo `es_core_news_sm` instalado.

## Por qué no se detectó antes
El entorno donde se desarrolló y probó originalmente C1/C2 (incluyendo el
build de Docker) ya tenía `click` instalado previamente por otra razón,
así que nunca se manifestó ahí. Solo apareció al instalar en un `.venv`
nuevo y limpio — que es exactamente lo que hace `docker build` cada vez
(empieza de una imagen base limpia), así que **el build de Docker
también habría fallado** con este error si no se hubiera corregido a
tiempo. Lección: `pip install --dry-run` no es suficiente para detectar
esta clase de problema (no ejecuta imports); hay que probar la
instalación en un entorno realmente limpio de vez en cuando, no solo
confiar en que "ya funcionaba antes" en un entorno con historial.
