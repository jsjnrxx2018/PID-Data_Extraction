"""Create the MinIO bucket and optionally import files from /seed."""

from __future__ import annotations

import os
import time
from pathlib import Path

from minio import Minio


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


endpoint = setting("MINIO_ENDPOINT", "minio:9000")
access_key = setting("MINIO_ACCESS_KEY")
secret_key = setting("MINIO_SECRET_KEY")
bucket = setting("MINIO_BUCKET", "pid-projects")
seed_root = Path(setting("MINIO_SEED_DIR", "/seed"))

if not access_key or not secret_key:
    raise SystemExit("MINIO_ACCESS_KEY and MINIO_SECRET_KEY are required")

client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=False)
for attempt in range(60):
    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
        break
    except Exception:
        if attempt == 59:
            raise
        time.sleep(2)

uploaded = 0
skipped = 0
if seed_root.is_dir():
    for source in sorted(seed_root.rglob("*")):
        if not source.is_file() or source.name == "README.md":
            continue
        object_name = source.relative_to(seed_root).as_posix()
        try:
            existing = client.stat_object(bucket, object_name)
            if existing.size == source.stat().st_size:
                skipped += 1
                continue
        except Exception:
            pass
        client.fput_object(bucket, object_name, str(source))
        uploaded += 1

print(f"MinIO bucket ready: {bucket}; uploaded={uploaded}; skipped={skipped}")
