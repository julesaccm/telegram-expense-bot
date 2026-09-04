#!/usr/bin/env bash
# Empaqueta src/ + la dependencia cryptography (compilada para la
# arquitectura x86_64 de Lambda) en lambda-deploy.zip, listo para subir a
# la consola de AWS Lambda.
#
# Uso:
#   bash scripts/deploy.sh
#
# Requiere: pip, zip. Se ejecuta desde la raíz del repo.

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "Limpiando build anterior..."
rm -rf build lambda-deploy.zip

echo "Copiando código fuente..."
mkdir -p build
cp -r src/* build/

echo "Instalando dependencias externas (cryptography) para Lambda (x86_64, Python 3.13)..."
pip install \
  --platform manylinux2014_x86_64 \
  --implementation cp \
  --python-version 3.13 \
  --only-binary=:all: \
  --target build \
  cryptography

echo "Empaquetando lambda-deploy.zip..."
cd build
zip -rq ../lambda-deploy.zip . -x "*.dist-info/*"
cd ..
rm -rf build

echo ""
echo "Listo: lambda-deploy.zip"
echo "Súbelo en la consola de Lambda: Código -> Cargar desde -> Archivo .zip"
