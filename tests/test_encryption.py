"""
Pruebas del cifrado del refresh token (src/oauth/encryption.py).

Genera su propia llave de prueba (no usa la llave real del proyecto), así
que es seguro correrlas en cualquier máquina sin exponer secretos reales.

Ejecutar con:
    PYTHONPATH=src pytest tests/         (Linux/Mac)
    $env:PYTHONPATH="src"; pytest tests/ (Windows PowerShell)
"""

import sys
import os

# La llave debe existir ANTES de importar el módulo (se lee al importar).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cryptography.fernet import Fernet  # noqa: E402

os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()

from oauth import encryption  # noqa: E402


def test_encrypt_decrypt_roundtrip():
    original = "1//0gExampleRefreshTokenFalso"
    encrypted = encryption.encrypt(original)

    assert encrypted != original  # de verdad se transformó
    assert encryption.decrypt(encrypted) == original  # y se puede recuperar


def test_encrypted_values_no_son_predecibles_entre_llamadas():
    # Fernet incluye un nonce aleatorio, así que cifrar el mismo texto dos
    # veces debe dar resultados distintos (aunque ambos descifren igual).
    original = "mismo-texto"
    encrypted_1 = encryption.encrypt(original)
    encrypted_2 = encryption.encrypt(original)

    assert encrypted_1 != encrypted_2
    assert encryption.decrypt(encrypted_1) == original
    assert encryption.decrypt(encrypted_2) == original
