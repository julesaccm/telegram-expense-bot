# `src/oauth/encryption.py`

Cifrado simétrico (Fernet, sobre AES) para proteger el `refresh_token` de
cada usuario antes de guardarlo en DynamoDB.

## Funciones

### `encrypt(plain_text: str) -> str`
Cifra un texto plano y regresa el token cifrado (string).

### `decrypt(token: str) -> str`
Descifra un token previamente cifrado con `encrypt`.

## Nota de diseño: lectura perezosa de la llave
`_get_fernet()` lee `ENCRYPTION_KEY` y construye el objeto `Fernet` **en
cada llamada**, no una sola vez al importar el módulo. Antes se leía solo
al importar, lo que causó un bug real de aislamiento entre pruebas
automatizadas (ver `docs/fases/fase-12-categorias-personalizadas.md`): si
otro módulo importaba `encryption.py` indirectamente antes de que la
variable de entorno estuviera configurada, quedaba "congelado" sin llave
para el resto del proceso — Python no vuelve a ejecutar un módulo ya
importado.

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
- Dependencia externa: `cryptography`. Desde la Fase A se instala dentro
  de la imagen de Docker (`requirements.txt` + build de la imagen), ya no
  requiere el empaquetado manual con `pip install --platform
  manylinux...` que se usaba con el `.zip` (ver
  `docs/fases/fase-11-docker-ecr.md`).
