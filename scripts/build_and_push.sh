#!/usr/bin/env bash
# Construye la imagen de la Lambda y la sube a Amazon ECR.
#
# Requiere: docker, aws-cli configurado con el usuario IAM del proyecto.
# Se ejecuta desde la raíz del repo.
#
# Uso:
#   bash scripts/build_and_push.sh

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

REGION="us-east-1"                    # convención del proyecto (ver docs/fases/fase-02-aws-lambda.md)
REPO_NAME="telegram-expense-bot"

echo "Detectando cuenta de AWS..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
ECR_URI="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${REPO_NAME}"

echo "Verificando si el repositorio ECR ya existe..."
if ! aws ecr describe-repositories --repository-names "$REPO_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "Creando repositorio ECR '$REPO_NAME'..."
  aws ecr create-repository --repository-name "$REPO_NAME" --region "$REGION" >/dev/null
else
  echo "El repositorio ya existe, se reutiliza."
fi

echo "Autenticando Docker contra ECR..."
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"

echo "Construyendo la imagen (linux/amd64, igual sin importar tu máquina)..."
docker build --platform linux/amd64 -t "$REPO_NAME" .

echo "Etiquetando y subiendo la imagen..."
docker tag "$REPO_NAME:latest" "$ECR_URI:latest"
docker push "$ECR_URI:latest"

echo ""
echo "Listo. URI de la imagen:"
echo "$ECR_URI:latest"
echo ""
echo "Primera vez: crea la función Lambda en la consola eligiendo 'Imagen de"
echo "contenedor' y pegando este URI."
echo "Actualizaciones posteriores:"
echo "  aws lambda update-function-code --function-name <nombre> --image-uri $ECR_URI:latest --region $REGION"
