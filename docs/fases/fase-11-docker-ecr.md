# Fase A — Migración de despliegue: .zip → imagen de contenedor (Docker/ECR)

## Por qué

Los dos incidentes de "arm64 vs x86_64" y "wheel incompatible" que tuvimos
con `cryptography` (ver `docs/fases/fase-02-aws-lambda.md` y
`fase-05-oauth.md`) son síntomas del mismo problema de fondo: empaquetar
dependencias nativas a mano para una arquitectura específica es frágil.
Una imagen de Docker construida con `--platform linux/amd64` elimina esa
clase de bug de raíz — Docker compila las dependencias dentro del propio
contenedor de destino, no hay que adivinar plataforma/versión de Python a
mano.

## ⚠️ Esto crea una función Lambda NUEVA, no actualiza la existente

El tipo de paquete de una función Lambda (`Zip` vs `Imagen de contenedor`)
**se define al crear la función y no se puede cambiar después**. No es
posible "convertir" la función `.zip` actual a imagen — hay que crear una
función nueva.

## Archivos nuevos

- **`Dockerfile`** (raíz del repo) — imagen base
  `public.ecr.aws/lambda/python:3.13`, instala `requirements.txt`, descarga
  el modelo de español de spaCy (`es_core_news_md`, ~70MB, incluye
  vectores de palabras — ver más abajo), copia `src/`, handler
  `handler.lambda_handler` (mismo que antes).
- **`scripts/build_and_push.sh`** / **`scripts/build_and_push.ps1`** —
  automatizan: detectar la cuenta de AWS, crear el repo de ECR si no
  existe, autenticar Docker, construir con `--platform linux/amd64`, y
  subir la imagen.
- **`requirements.txt`** se limpió: traía `requests`, `google-auth`,
  `google-auth-oauthlib`, `google-api-python-client` del scaffold inicial
  del proyecto, que nunca se usaron (todo el proyecto llama a las APIs de
  Google/Telegram directamente con `urllib`, sin SDKs). Queda
  `cryptography`, `boto3` (ya incluido en la imagen base de Lambda, se
  deja explícito para fijar versión), y `spacy` (nuevo, ver abajo).

## Versiones fijadas (a partir de esta actualización)

Para evitar que un `pip install` futuro (cada `docker build` reinstala
desde cero) traiga sin avisar una versión nueva incompatible —
exactamente el tipo de problema que ya tuvimos con arquitecturas de
Lambda— `requirements.txt` fija versiones exactas, no rangos:

```
cryptography==50.0.1
boto3==1.43.90
spacy==3.8.14
```

El modelo de spaCy también se fija por versión exacta, instalándolo desde
la URL directa del wheel (`es_core_news_md-3.8.0`) en vez de `python -m
spacy download es_core_news_md`, que resuelve dinámicamente "la versión
compatible más reciente" — con la URL fija, el build es 100%
reproducible sin importar cuándo se corra.

Todas estas versiones se verificaron antes de fijarse: existen en
PyPI/GitHub Releases (se confirmó con peticiones HTTP directas), y
`pip install --dry-run` resuelve sin conflictos de dependencias entre
ellas.

**Mantenimiento futuro:** cuando se quiera actualizar alguna de estas
versiones, hay que hacerlo a propósito (no automáticamente) — cambiar el
número en `requirements.txt`/`Dockerfile`, reconstruir la imagen, y
correr la checklist de pruebas antes de desplegar a producción.

## Por qué spaCy (y por qué ahora sí cabe)

La Fase C (clasificación de categorías por palabras clave) necesita
identificar sustantivos de verdad y normalizar variantes de una palabra
(plurales, conjugaciones, acentos) — algo que un filtro manual de
palabras vacías no puede hacer bien. Con el `.zip` anterior, meter una
librería de NLP como spaCy (con su modelo de idioma) era poco práctico
por el límite de tamaño; con una imagen de contenedor (límite de 10GB) ya
no hay ese problema.

Se eligió **`es_core_news_md`** (no la versión `sm`) porque incluye
vectores de palabras — permite en el futuro hacer matching por
"significado parecido" (ej. reconocer que "restaurante" se relaciona con
"Comida" aunque el usuario nunca haya usado esa palabra exacta antes),
no solo coincidencia exacta de palabra/lema.

## Permisos IAM nuevos

Se agregaron a `infra/iam-policy-telegram-expense-bot.json`:
- Gestión del repositorio ECR del proyecto (crear, subir capas/imágenes,
  listar), acotada a repos que empiecen con `telegram-expense-bot`.
- `ecr:GetAuthorizationToken` — **obligatoriamente** con `Resource: "*"`,
  es una acción a nivel de cuenta que AWS no permite acotar a un
  repositorio específico (documentado así por AWS).

Si tu usuario IAM ya se creó con la versión anterior de esta política, hay
que actualizarla en IAM → Políticas → busca
`telegram-expense-bot-admin-policy` → Editar → pega el JSON actualizado.

## Pasos de migración

1. **Construir y subir la imagen** (primera vez):
   ```bash
   bash scripts/build_and_push.sh        # Linux/Mac
   # .\scripts\build_and_push.ps1          (Windows PowerShell, requiere Docker Desktop corriendo)
   ```
   El script imprime la URI de la imagen en ECR al final.

2. **Crear la función Lambda nueva** (consola):
   - Lambda → Crear función → **Contenedor de imagen** (no "Autor desde cero").
   - Nombre: algo que siga empezando con `telegram-expense-bot` para que
     ya quede cubierto por la política IAM (ej.
     `telegram-expense-bot-docker` durante la transición).
   - URI de imagen: la que imprimió el script.
   - Rol de ejecución: reutilizar `telegram-expense-bot-lambda-role` (el
     mismo de siempre, es independiente del tipo de paquete).
   - Arquitectura: `x86_64` (coincide con `--platform linux/amd64`).

3. **Configurar la función nueva igual que la anterior**:
   - Variables de entorno: copiar todas las de la función vieja.
   - Timeout: 25s (igual que antes).
   - Function URL: crear una nueva (auth `NONE`, sin CORS).

4. **Reapuntar servicios externos a la nueva Function URL**:
   - `setWebhook` de Telegram con la nueva URL.
    ```bash
     curl "https://api.telegram.org/bot<TU_TELEGRAM_BOT_TOKEN>/setWebhook?url=<TU_NUEVA_FUNCTION_URL>&secret_token=<TU_TELEGRAM_WEBHOOK_SECRET>"
    ```
   - `GOOGLE_REDIRECT_URI` en `.env`, en las variables de entorno de la
     función nueva, **y** en Google Cloud Console → Credenciales → URIs
     de redirección autorizados.

5. **Probar** la checklist básica (`/start`, un gasto, `/deshacer`) contra
   la función nueva antes de dar de baja la anterior.

6. **Decomisionar la función vieja** (Lambda → la función `.zip` original
   → Eliminar), una vez confirmado que todo funciona.

## Memoria de Lambda: incidente real y requisito actualizado

**Síntoma:** tras desplegar C1/C2 (que agregan `spacy`), el bot dejó de
responder por completo — ni siquiera `/ayuda` (que no hace nada pesado)
respondía, y cuando lo hacía, tardaba 10+ segundos en vez de ser
instantáneo.

**Causa:** la función seguía en la memoria default de creación (128 o
512 MB). `spacy` trae consigo `numpy`, `thinc`, `blis` — librerías de
cómputo numérico que necesitan bastante más RAM solo para *importarse*
(antes de siquiera cargar el modelo) que lo que usábamos antes
(`cryptography` nada más). En Lambda, la memoria configurada también
determina cuánto CPU se asigna — con poca memoria, no solo hay poco RAM,
sino que **todo el cómputo se vuelve mucho más lento**, incluyendo
operaciones que antes eran instantáneas.

**Fix:** subir la memoria de la función a **1024 MB como mínimo**
(Configuración → Configuración general → Editar). Confirmado con datos
reales de CloudWatch: el uso real de memoria del proceso ronda 200-300
MB, así que 1024 MB deja margen cómodo. Tras el cambio, el bot volvió a
responder con la velocidad de antes.

**Nota de costo:** contraintuitivamente, subir la memoria a veces
**reduce** el costo total en vez de aumentarlo — Lambda cobra por
memoria × duración, y si más memoria (más CPU) hace que la función
termine mucho más rápido, la duración baja lo suficiente para compensar
de sobra el memoria más alta.

## Flujo de actualización de código, de ahora en adelante

Para cualquier cambio de código futuro, en vez de `scripts/deploy.sh`
(que generaba el `.zip`), se usa:
```bash
bash scripts/build_and_push.sh
aws lambda update-function-code --function-name <nombre-de-la-funcion> \
  --image-uri <la-URI-que-imprimió-el-script> --region us-east-1
```
`scripts/deploy.sh`/`.ps1` (basados en zip) quedan obsoletos y se pueden
borrar una vez completada la migración.
