"""
Cifrado simétrico (Fernet/AES) para proteger el refresh token en reposo
antes de guardarlo en DynamoDB.

La llave se genera una sola vez y se guarda como variable de entorno
ENCRYPTION_KEY (ver README para el comando de generación).
"""

import os
from cryptography.fernet import Fernet

_ENCRYPTION_KEY = os.environ.get("ENCRYPTION_KEY")
_fernet = Fernet(_ENCRYPTION_KEY.encode()) if _ENCRYPTION_KEY else None


def encrypt(plain_text: str) -> str:
    if not _fernet:
        raise RuntimeError("ENCRYPTION_KEY no configurada")
    return _fernet.encrypt(plain_text.encode()).decode()


def decrypt(token: str) -> str:
    if not _fernet:
        raise RuntimeError("ENCRYPTION_KEY no configurada")
    return _fernet.decrypt(token.encode()).decode()
