#!/usr/bin/env python3
"""
Registra la lista de comandos del bot ante la API de Telegram
(`setMyCommands`), Fase F6 (menú persistente).

Esto es lo que hace que aparezca el botón de menú nativo de Telegram
(el ícono redondo junto al campo de texto, o el atajo "/" del teclado)
con la lista de comandos y su descripción — sin esto, escribir "/" no
sugiere nada. Es una acción de configuración de una sola vez (como
`setWebhook`, ver docs/comandos.md), no corre en cada request de la
Lambda.

Requiere la variable de entorno TELEGRAM_BOT_TOKEN (la misma que usa la
Lambda). No tiene dependencias externas — solo la librería estándar.

Uso:
    export TELEGRAM_BOT_TOKEN="<tu token>"
    python3 scripts/set_bot_commands.py
"""

import json
import os
import sys
import urllib.request

# Mismo orden que HELP_TEXT en src/handler.py. La descripción tiene un
# límite de 256 caracteres impuesto por Telegram — todas están muy por
# debajo, así que no se valida aquí.
COMANDOS = [
    {"command": "start", "description": "Conectar tu cuenta de Google (primera vez)"},
    {"command": "reautorizar", "description": "Reconectar tu cuenta si el acceso expiró o lo revocaste"},
    {"command": "resumen", "description": "Ver un resumen de tus gastos: semana, mes o año"},
    {"command": "corregir", "description": "Corregir la categoría o método de pago del último gasto"},
    {"command": "deshacer", "description": "Borrar el último gasto registrado"},
    {"command": "categorias", "description": "Ver o administrar tus categorías personalizadas"},
    {"command": "pago", "description": "Ver o configurar tu método de pago por default"},
    {"command": "ayer", "description": "Registrar un gasto con la fecha de ayer"},
    {"command": "fecha", "description": "Registrar un gasto con una fecha específica (DD/MM/AAAA)"},
    {"command": "cancelar", "description": "Cancelar un gasto que quedó a medias esperando una respuesta"},
    {"command": "ayuda", "description": "Ver la lista de comandos y el menú de botones"},
]


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Falta la variable de entorno TELEGRAM_BOT_TOKEN.", file=sys.stderr)
        sys.exit(1)

    url = f"https://api.telegram.org/bot{token}/setMyCommands"
    payload = json.dumps({"commands": COMANDOS}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(req, timeout=10) as response:
        body = json.loads(response.read().decode("utf-8"))

    if not body.get("ok"):
        print(f"Telegram respondió con un error: {body}", file=sys.stderr)
        sys.exit(1)

    print(f"Listo: {len(COMANDOS)} comandos registrados como menú persistente.")
    print(json.dumps(body, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
