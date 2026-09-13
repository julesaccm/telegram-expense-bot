"""
Cifrado simétrico (Fernet/AES) para proteger el refresh token en reposo
antes de guardarlo en DynamoDB.

La llave se genera una sola vez y se guarda como variable de entorno
ENCRYPTION_KEY (ver README para el comando de generación).

Nota de diseño: la llave se lee en cada llamada (no una sola vez al
importar el módulo). Antes se leía solo al importar, lo que causaba un
bug sutil de aislamiento entre pruebas automatizadas: si otro módulo
importaba este archivo antes de que la variable de entorno estuviera
configurada, quedaba "congelado" sin llave para el resto del proceso.
"""

import os
from cryptography.fernet import Fernet


def _get_fernet() -> Fernet:
    encryption_key = os.environ.get("ENCRYPTION_KEY")
    if not encryption_key:
        raise RuntimeError("ENCRYPTION_KEY no configurada")
    return Fernet(encryption_key.encode())


def encrypt(plain_text: str) -> str:
    return _get_fernet().encrypt(plain_text.encode()).decode()


def decrypt(token: str) -> str:
    return _get_fernet().decrypt(token.encode()).decode()
