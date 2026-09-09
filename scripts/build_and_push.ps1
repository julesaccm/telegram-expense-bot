# Construye la imagen de la Lambda y la sube a Amazon ECR.
#
# Requiere: Docker Desktop corriendo, aws-cli configurado con el usuario
# IAM del proyecto. Se ejecuta desde la raíz del repo.
#
# Uso:
#   .\scripts\build_and_push.ps1

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$Region = "us-east-1"                 # convención del proyecto
$RepoName = "telegram-expense-bot"

Write-Host "Detectando cuenta de AWS..."
$AccountId = aws sts get-caller-identity --query Account --output text
$EcrUri = "$AccountId.dkr.ecr.$Region.amazonaws.com/$RepoName"

Write-Host "Verificando si el repositorio ECR ya existe..."
$repoExists = aws ecr describe-repositories --repository-names $RepoName --region $Region 2>$null
if (-not $repoExists) {
    Write-Host "Creando repositorio ECR '$RepoName'..."
    aws ecr create-repository --repository-name $RepoName --region $Region | Out-Null
} else {
    Write-Host "El repositorio ya existe, se reutiliza."
}

Write-Host "Autenticando Docker contra ECR..."
(aws ecr get-login-password --region $Region) | docker login --username AWS --password-stdin "$AccountId.dkr.ecr.$Region.amazonaws.com"

Write-Host "Construyendo la imagen (linux/amd64, igual sin importar tu maquina)..."
docker build --platform linux/amd64 -t $RepoName .

Write-Host "Etiquetando y subiendo la imagen..."
docker tag "${RepoName}:latest" "${EcrUri}:latest"
docker push "${EcrUri}:latest"

Write-Host ""
Write-Host "Listo. URI de la imagen:"
Write-Host "${EcrUri}:latest"
Write-Host ""
Write-Host "Primera vez: crea la funcion Lambda en la consola eligiendo 'Imagen de"
Write-Host "contenedor' y pegando este URI."
Write-Host "Actualizaciones posteriores:"
Write-Host "  aws lambda update-function-code --function-name <nombre> --image-uri ${EcrUri}:latest --region $Region"
