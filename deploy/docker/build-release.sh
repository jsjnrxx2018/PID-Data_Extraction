#!/usr/bin/env sh
set -eu

here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
version=${1:-1.0.0}
source_version=${SOURCE_APP_VERSION:-1.0.0}
name="rag-cli-docker-$version"
target="$root/release/$name"

rm -rf "$target"
mkdir -p "$target/images" "$target/minio-seed"

cp "$here/compose.runtime.yaml" "$target/compose.yaml"
cp "$here/docker.env.example" "$target/docker.env.example"
cp "$here/README.md" "$target/README.md"
cp "$here/load-images.sh" "$target/load-images.sh"
cp "$here/load-images.bat" "$target/load-images.bat"
cp "$here/start-release.sh" "$target/start.sh"
cp "$here/start-release.bat" "$target/start.bat"
cp "$here/stop.sh" "$target/stop.sh"
cp "$here/stop.bat" "$target/stop.bat"
cp -a "$here/minio-seed/." "$target/minio-seed/"
chmod +x "$target/load-images.sh" "$target/start.sh" "$target/stop.sh"

docker image inspect "rag-cli-backend:$source_version" >/dev/null
docker image inspect "rag-cli-frontend:$source_version" >/dev/null
docker image inspect "quay.io/minio/minio:RELEASE.2025-06-13T11-33-47Z" >/dev/null
if [ "$version" != "$source_version" ]; then
  docker tag "rag-cli-backend:$source_version" "rag-cli-backend:$version"
  docker tag "rag-cli-frontend:$source_version" "rag-cli-frontend:$version"
fi
docker save \
  "rag-cli-backend:$version" \
  "rag-cli-frontend:$version" \
  "quay.io/minio/minio:RELEASE.2025-06-13T11-33-47Z" \
  | gzip -1 > "$target/images/rag-cli-images.tar.gz"

sed -i "s/^APP_VERSION=.*/APP_VERSION=$version/" "$target/docker.env.example"

rm -f "$root/release/$name.zip"
(cd "$root/release" && zip -1 -qr "$name.zip" "$name")

echo "Release directory: $target"
echo "Release archive: $root/release/$name.zip"
