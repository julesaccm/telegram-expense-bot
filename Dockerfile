# Imagen de contenedor para AWS Lambda, en vez de .zip.
#
# Ventaja sobre el enfoque anterior (zip + pip install --platform manylinux...):
# Docker construye las dependencias nativas (ej. cryptography) para la
# arquitectura exacta del contenedor, sin tener que adivinar/emparejar
# manualmente plataforma + versión de Python + arquitectura de Lambda.
# Esto es justo lo que nos mordió dos veces antes (arm64 vs x86_64).
#
# Build (siempre con --platform linux/amd64 explícito, sin importar en qué
# máquina se compile):
#   docker build --platform linux/amd64 -t telegram-expense-bot .
#
# Ver scripts/build_and_push.sh o scripts/build_and_push.ps1 para el flujo
# completo de build + push a ECR.

FROM public.ecr.aws/lambda/python:3.13

# Instalar dependencias primero (aprovecha el cache de capas de Docker:
# si solo cambia el código en src/, no se reinstalan las dependencias).
COPY requirements.txt .
RUN pip install -r requirements.txt

# Modelo de español de spaCy (lematización, análisis gramatical y
# vectores de palabras para matching semántico de categorías — Fase C).
# ~70MB, sin problema dentro del límite de 10GB de imágenes de Lambda.
#
# Se instala con una URL de wheel fija (no "spacy download es_core_news_md",
# que resuelve dinámicamente "la versión compatible más reciente" y podría
# cambiar sola con el tiempo) para que el build sea 100% reproducible,
# igual que las versiones fijas en requirements.txt.
RUN pip install https://github.com/explosion/spacy-models/releases/download/es_core_news_md-3.8.0/es_core_news_md-3.8.0-py3-none-any.whl

# Copiar el código de la función.
COPY src/ ${LAMBDA_TASK_ROOT}

# Debe coincidir con el "Handler" configurado en Lambda.
CMD ["handler.lambda_handler"]
