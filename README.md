# Bot de Registro de Gastos vía Telegram

Bot que registra gastos enviados en lenguaje natural por Telegram y los guarda
automáticamente en un Google Sheet propio de cada usuario.

Stack: Telegram Bot API · AWS Lambda (Function URL) · Google OAuth 2.0 · Google Sheets API

## Estado

- [x] Fase 1 — Registro del bot en Telegram (@BotFather)
- [ ] Fase 2 — Infraestructura AWS (Lambda + Function URL, rol IAM)
- [ ] Fase 3 — Webhook (setWebhook + secret token)
- [ ] Fase 4 — Pantalla de consentimiento OAuth y credenciales en Google Cloud
- [ ] Fase 5 — Flujo OAuth (autorización, callback, refresco de tokens)
- [ ] Fase 6 — Motor de extracción (reglas + respaldo LLM)
- [ ] Fase 7 — Integración con Google Sheets API
- [ ] Fase 8 — Mensajería de confirmación y manejo de errores
- [ ] Fase 9 — Pruebas de extremo a extremo
- [ ] Fase 10 — Empaquetado y despliegue final

## Estructura

```
telegram-expense-bot/
├── src/
│   ├── handler.py          # Punto de entrada de Lambda
│   ├── telegram/            # Webhook y mensajería de Telegram
│   ├── oauth/                # Autorización OAuth 2.0 con Google
│   ├── extraction/           # Parseo de monto/categoría (reglas + LLM)
│   └── sheets/                # Cliente de Google Sheets API
├── infra/                # Definición de infraestructura (SAM/CDK, IAM)
├── tests/
├── docs/                 # Documentación y propuesta original
├── requirements.txt
├── .env.example
└── .gitignore
```

## Setup local

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar valores
```

## Pruebas

```bash
pip install -r requirements.txt        # incluye spacy (Fase C)
pip install -r requirements-dev.txt

# El modelo de spaCy no viene en requirements.txt (se instala aparte,
# igual que en el Dockerfile, para fijar la versión exacta):
pip install https://github.com/explosion/spacy-models/releases/download/es_core_news_sm-3.8.0/es_core_news_sm-3.8.0-py3-none-any.whl

PYTHONPATH=src pytest tests/ -v          # Linux/Mac
# $env:PYTHONPATH="src"; pytest tests/ -v   (Windows PowerShell)
```

## Empaquetar y desplegar a Lambda

```bash
bash scripts/deploy.sh       # Linux/Mac
# .\scripts\deploy.ps1         (Windows PowerShell)
```

Genera `lambda-deploy.zip`, listo para subir en la consola de Lambda
(Código → Cargar desde → Archivo .zip). Ver `docs/fases/fase-10-*.md`
para la checklist completa de despliegue.


## Requisitos previos

- Bot registrado en Telegram vía @BotFather
- Cuenta AWS con permisos para Lambda, IAM y DynamoDB
- Proyecto en Google Cloud (console.cloud.google.com) con APIs de Sheets
  y Drive habilitadas, y pantalla de consentimiento OAuth configurada
- Política de privacidad publicada (requisito de Google para OAuth)
