@echo off
setlocal EnableExtensions
title RAG CLI Docker Start
cd /d "%~dp0"

echo.
echo [RAG-CLI] Checking Docker Desktop...
docker info >nul 2>&1
if errorlevel 1 goto :docker_error

if not exist docker.env (
  copy docker.env.example docker.env >nul
  echo [INFO] Created docker.env.
  echo Edit MINIO_ROOT_PASSWORD, then run start.bat again.
  goto :failed
)

echo [RAG-CLI] Checking application images...
set "APP_VERSION=1.0.0"
for /f "tokens=1,* delims==" %%A in ('findstr /b "APP_VERSION=" docker.env') do set "APP_VERSION=%%B"
docker image inspect rag-cli-backend:%APP_VERSION% >nul 2>&1
if errorlevel 1 (
  echo [INFO] Images are not loaded. Importing images, please wait...
  call load-images.bat
  if errorlevel 1 goto :failed
)

echo [RAG-CLI] Starting frontend, backend and MinIO...
docker compose --env-file docker.env -f compose.yaml up -d
if errorlevel 1 goto :compose_error

set "APP_PORT=5173"
for /f "tokens=1,* delims==" %%A in ('findstr /b "APP_PORT=" docker.env') do set "APP_PORT=%%B"
echo.
echo [OK] Started. Open http://localhost:%APP_PORT%
echo Stop with stop.bat
goto :done

:docker_error
echo [ERROR] Docker Desktop is not running, or Docker is not available in PATH.
echo Start Docker Desktop, wait until the engine is running, then retry.
goto :failed

:compose_error
echo [ERROR] Docker Compose failed. Run this command to see details:
echo docker compose --env-file docker.env -f compose.yaml logs
goto :failed

:failed
echo.
echo Startup failed. Press any key to close this window.
pause >nul
exit /b 1

:done
echo.
echo Press any key to close this window.
pause >nul
exit /b 0
