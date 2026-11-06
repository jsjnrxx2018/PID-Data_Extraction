#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
docker compose --env-file docker.env -f compose.yaml down
