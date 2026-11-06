@echo off
setlocal EnableExtensions
title RAG CLI Docker Image Import
cd /d "%~dp0"

if not exist "images\rag-cli-images.tar.gz" (
  echo [ERROR] Missing images\rag-cli-images.tar.gz.
  echo Extract the complete deployment package before running this script.
  exit /b 1
)

echo Importing Docker images. This may take several minutes...
docker load -i "images\rag-cli-images.tar.gz"
if errorlevel 1 (
  echo [ERROR] Docker image import failed.
  exit /b 1
)
echo Docker image import completed.
exit /b 0
