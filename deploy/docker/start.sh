#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")"

if [ ! -f docker.env ]; then
  cp docker.env.example docker.env
  echo "已生成 deploy/docker/docker.env。请修改 MinIO 密码后重新运行。"
  exit 1
fi

docker compose --env-file docker.env -f compose.yaml up -d --build
echo "启动完成。应用地址：http://localhost:$(sed -n 's/^APP_PORT=//p' docker.env | head -1)"
