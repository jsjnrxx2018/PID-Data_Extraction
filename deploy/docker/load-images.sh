#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"

archive="images/rag-cli-images.tar.gz"
if [ ! -f "$archive" ]; then
  echo "未找到 $archive"
  exit 1
fi

docker load -i "$archive"
echo "Docker 镜像导入完成。"
