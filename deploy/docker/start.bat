@echo off
setlocal
cd /d "%~dp0"

if not exist docker.env (
  copy docker.env.example docker.env >nul
  echo 已生成 deploy\docker\docker.env，请修改 MinIO 密码后重新运行。
  exit /b 1
)

docker compose --env-file docker.env -f compose.yaml up -d --build
if errorlevel 1 exit /b 1
echo 启动完成，请访问 http://localhost:5173
