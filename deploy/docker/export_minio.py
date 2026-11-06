"""Export one MinIO bucket into a portable seed directory."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from minio import Minio


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


endpoint = setting("MINIO_ENDPOINT", "127.0.0.1:9000")
access_key = setting("MINIO_ACCESS_KEY")
secret_key = setting("MINIO_SECRET_KEY")
bucket = setting("MINIO_BUCKET", "pid-projects")
target_root = Path(setting("MINIO_EXPORT_DIR", "/export")).resolve()

if not access_key or not secret_key:
    raise SystemExit("MINIO_ACCESS_KEY and MINIO_SECRET_KEY are required")

client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=False)
target_root.mkdir(parents=True, exist_ok=True)
downloaded = skipped = 0

for item in client.list_objects(bucket, recursive=True):
    object_name = item.object_name
    relative = PurePosixPath(object_name)
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise RuntimeError(f"Unsafe object name: {object_name!r}")
    target = target_root.joinpath(*relative.parts)
    if not target.resolve().is_relative_to(target_root):
        raise RuntimeError(f"Object escapes export directory: {object_name!r}")
    if object_name.endswith("/"):
        target.mkdir(parents=True, exist_ok=True)
        continue
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == item.size:
        skipped += 1
        continue
    temporary = target.with_name(target.name + ".part")
    client.fget_object(bucket, object_name, str(temporary))
    temporary.replace(target)
    downloaded += 1

print(f"Export complete: bucket={bucket}; downloaded={downloaded}; skipped={skipped}")
