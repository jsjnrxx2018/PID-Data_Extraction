@echo off
setlocal
cd /d "%~dp0"
docker compose --env-file docker.env -f compose.yaml down
