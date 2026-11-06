#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"

if ! docker info >/dev/null 2>&1; then
  echo "Docker 未启动，请先启动 Docker Desktop 或 Docker Engine。"
  exit 1
fi

if [ ! -f docker.env ]; then
  cp docker.env.example docker.env
  echo "已生成 docker.env，请修改 MinIO 密码，然后再次运行。"
  exit 1
fi

version=$(sed -n 's/^APP_VERSION=//p' docker.env | head -1)
if ! docker image inspect "rag-cli-backend:${version:-1.0.0}" >/dev/null 2>&1; then
  ./load-images.sh
fi

docker compose --env-file docker.env -f compose.yaml up -d
port=$(sed -n 's/^APP_PORT=//p' docker.env | head -1)
echo "启动完成。应用地址：http://localhost:${port:-5173}"
