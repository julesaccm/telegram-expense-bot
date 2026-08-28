"""
Punto de entrada de AWS Lambda (Function URL).

Recibe el webhook de Telegram, delega en los módulos correspondientes
(oauth, extraction, sheets) y responde al usuario.
"""

import json


def lambda_handler(event, context):
    # TODO Fase 3: parsear el update de Telegram y validar secret token
    body = json.loads(event.get("body", "{}"))

    # TODO Fase 5/6/7: OAuth, extracción y escritura en Sheets

    return {
        "statusCode": 200,
        "body": json.dumps({"ok": True}),
    }
