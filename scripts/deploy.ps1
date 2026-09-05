# Empaqueta src/ + la dependencia cryptography (compilada para la
# arquitectura x86_64 de Lambda) en lambda-deploy.zip, listo para subir a
# la consola de AWS Lambda.
#
# Uso:
#   .\scripts\deploy.ps1
#
# Requiere: pip, Compress-Archive (viene con PowerShell). Se ejecuta desde
# la raíz del repo.

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "Limpiando build anterior..."
Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
Remove-Item -Force lambda-deploy.zip -ErrorAction SilentlyContinue

Write-Host "Copiando código fuente..."
New-Item -ItemType Directory -Force -Path build | Out-Null
Copy-Item -Recurse -Force src\* build\

Write-Host "Instalando dependencias externas (cryptography) para Lambda (x86_64, Python 3.13)..."
pip install `
  --platform manylinux2014_x86_64 `
  --implementation cp `
  --python-version 3.13 `
  --only-binary=:all: `
  --target build `
  cryptography

Write-Host "Empaquetando lambda-deploy.zip..."
Compress-Archive -Path build\* -DestinationPath lambda-deploy.zip -Force
Remove-Item -Recurse -Force build

Write-Host ""
Write-Host "Listo: lambda-deploy.zip"
Write-Host "Súbelo en la consola de Lambda: Código -> Cargar desde -> Archivo .zip"
