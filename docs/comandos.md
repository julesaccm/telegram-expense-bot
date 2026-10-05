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

## Registrar el menú persistente de comandos (Fase F6)
Configura la lista de comandos que Telegram muestra en el botón de menú
nativo (el ícono redondo junto al campo de texto) y al escribir "/". Es
una acción de una sola vez, no corre en la Lambda — ver
`scripts/set_bot_commands.py`.
```bash
export TELEGRAM_BOT_TOKEN="<tu token>"
python3 scripts/set_bot_commands.py
```
Respuesta esperada: `"ok": true` con la lista de comandos confirmada. Si
cambias o agregas un comando en `HELP_TEXT` (`src/handler.py`), actualiza
también la lista `COMANDOS` del script y vuelve a correrlo.

### Solución de problemas: `SSLCertVerificationError` / "self-signed certificate in certificate chain"

Ocurre en macOS con instalaciones de Python descargadas de python.org
(incluyendo `.venv` creados a partir de esas instalaciones): a diferencia
de `curl`, ese Python no usa el llavero de certificados del sistema, sino
su propio bundle de certificados raíz — si no se instaló bien o quedó
desactualizado, cualquier request HTTPS falla así, aunque tu red y tu
token estén perfectamente bien.

**Cómo confirmarlo:** correr `curl -v https://api.telegram.org` en la
misma terminal. Si `curl` sí valida el certificado ("SSL certificate
verify ok.") pero el script de Python falla, es justo este problema (no
es la red, ni un antivirus, ni una VPN).

**Solución**, dentro del mismo `.venv` donde corres el script:
```bash
source .venv/bin/activate        # si no lo tienes ya activo
pip install --upgrade certifi
export SSL_CERT_FILE=$(python3 -c "import certifi; print(certifi.where())")
export SSL_CERT_DIR=$(dirname "$SSL_CERT_FILE")

python3 scripts/set_bot_commands.py
```
Esto le dice explícitamente a Python (vía OpenSSL) que use el bundle de
certificados de `certifi` en vez del suyo, que estaba roto o vacío.

**Alternativa** (arregla la instalación de raíz, no solo esta terminal):
correr el instalador oficial que trae Python.org, normalmente en
`/Applications/Python 3.13/Install Certificates.command`.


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
