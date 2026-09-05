"""
Flujo OAuth 2.0 con Google usando solo la librería estándar (urllib),
para no depender de google-auth-oauthlib en el paquete de Lambda.
"""

import json
import os
import urllib.parse
import urllib.request

from common.http_client import urlopen_with_retries

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI")

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/drive.file"


def build_auth_url(chat_id: str) -> str:
    """Construye el link de autorización que se le manda al usuario."""
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",   # necesario para recibir refresh_token
        "prompt": "consent",        # fuerza a que siempre regrese refresh_token
        "state": chat_id,           # así identificamos al usuario en el callback
    }
    return f"{AUTH_ENDPOINT}?{urllib.parse.urlencode(params)}"


def _post_form(url: str, data: dict) -> dict:
    encoded = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen_with_retries(req, timeout=10) as response:
        return json.loads(response.read().decode())


def exchange_code(code: str) -> dict:
    """Intercambia el código de autorización por access_token y refresh_token."""
    return _post_form(TOKEN_ENDPOINT, {
        "code": code,
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "grant_type": "authorization_code",
    })


def refresh_access_token(refresh_token: str) -> dict:
    """Obtiene un access_token nuevo usando el refresh_token guardado."""
    return _post_form(TOKEN_ENDPOINT, {
        "refresh_token": refresh_token,
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
        "grant_type": "refresh_token",
    })
