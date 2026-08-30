# `src/oauth/encryption.py`

Cifrado simétrico (Fernet, sobre AES) para proteger el `refresh_token` de
cada usuario antes de guardarlo en DynamoDB.

## Funciones

### `encrypt(plain_text: str) -> str`
Cifra un texto plano y regresa el token cifrado (string).

### `decrypt(token: str) -> str`
Descifra un token previamente cifrado con `encrypt`.

## Variables de entorno usadas
`ENCRYPTION_KEY` — llave Fernet generada una sola vez con:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Notas de seguridad
- La llave se generó **localmente**, nunca se compartió en el chat de
  desarrollo ni se subió al repositorio.
- Si se pierde la llave, todos los refresh tokens guardados quedan
  inutilizables (los usuarios tendrían que volver a autorizar con
  `/start`).
- Dependencia externa: `cryptography`. Como no viene incluida en el
  runtime de Lambda, debe empaquetarse manualmente en el `.zip` de
  despliegue (ver `docs/fases/fase-05-oauth.md`, sección "Despliegue").
