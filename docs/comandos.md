# Comandos usados durante el desarrollo

## Generar el secret token del webhook (Fase 3)
```bash
# macOS / Linux
python3 -c "import secrets; print(secrets.token_hex(32))"

# Windows PowerShell (Python 3.12+)
python -c "import secrets; print(secrets.token_hex(32))"
# alternativa si 'python' no está reconocido:
py -c "import secrets; print(secrets.token_hex(32))"
```

## Registrar el webhook con Telegram (Fase 3)
Se abre directamente en el navegador (reemplazando los valores reales):
```
https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=<FUNCTION_URL>&secret_token=<TELEGRAM_WEBHOOK_SECRET>
```
Respuesta esperada: `{"ok":true,"result":true,"description":"Webhook was set"}`

## Generar la llave de cifrado (Fase 5)
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Empaquetar la función Lambda con dependencias externas (Fase 5)
Necesario porque `cryptography` no viene incluida en el runtime de Lambda,
y debe compilarse para la arquitectura correcta (**x86_64**, ver Fase 2 y
Fase 5 sobre el problema de arquitectura arm64 vs x86_64):
```bash
mkdir build
cp -r src/* build/
pip install --platform manylinux2014_x86_64 --implementation cp \
  --python-version 3.13 --only-binary=:all: --target build cryptography

cd build
zip -rq ../lambda-deploy.zip . -x "*.dist-info/*"
```

## Git — flujo de trabajo del repo
```bash
git init
git add -A
git commit -m "mensaje descriptivo"

# Primera vez, usando GitHub CLI (crea el repo y hace push en un solo paso):
gh repo create telegram-expense-bot --private --source=. --push

# Después de la primera vez:
git push
```

Instalación de `gh` (GitHub CLI), si no lo tienes:
```bash
# macOS
brew install gh

# Windows
winget install --id GitHub.cli

# Linux (Debian/Ubuntu)
sudo apt install gh
```
Luego autenticar una sola vez por máquina: `gh auth login`
