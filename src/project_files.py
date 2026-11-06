"""Project-scoped file management for MinIO and local storage."""

import hashlib
import logging
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_UPLOAD_FILES = 50
_write_lock = threading.RLock()
logger = logging.getLogger(__name__)


def safe_path(value: str, allow_empty: bool = False) -> str:
    if not value and allow_empty:
        return ""
    if (not value or value != value.strip() or "\\" in value or ":" in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or any(p in {"", ".", ".."} or p.endswith((" ", ".")) for p in value.split("/"))):
        raise HTTPException(400, "路径无效，请使用项目内的相对路径")
    return value


@contextmanager
def storage_errors():
    try:
        yield
    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(404, "文件不存在") from None
    except Exception as error:
        code = getattr(error, "code", None)
        if code in {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}:
            raise HTTPException(404, "文件不存在") from None
        if code == "PreconditionFailed":
            raise HTTPException(409, "文件已被修改，请刷新后重试") from None
        logger.exception("Project file storage operation failed")
        raise HTTPException(503, "文件仓库暂时不可用，请稍后重试") from error


class ProjectFiles:
    def __init__(self, backend, root, client, bucket):
        self.backend, self.root, self.client, self.bucket = backend, root, client, bucket

    def local(self, project, path):
        root = self.root().resolve()
        project_root = root / project
        candidate = project_root / path
        # Refuse symlinks, including links which point into a different project.
        for part in (candidate, *candidate.parents):
            if part == root:
                break
            if part.is_symlink():
                raise HTTPException(400, "不允许操作符号链接")
        if not candidate.resolve().is_relative_to(project_root.resolve()):
            raise HTTPException(400, "路径不属于当前项目")
        return candidate

    def key(self, project, path):
        return f"{project}/{path}"

    def stat(self, project, path):
        if self.backend() == "minio":
            item = self.client().stat_object(self.bucket(), self.key(project, path))
            return {"path": path, "name": path.rsplit("/", 1)[-1], "is_dir": False,
                    "size": item.size, "etag": item.etag,
                    "modified": item.last_modified.isoformat() if item.last_modified else None}
        file = self.local(project, path)
        if not file.is_file():
            raise HTTPException(404, "文件不存在")
        with file.open("rb") as stream:
            etag = hashlib.file_digest(stream, "sha256").hexdigest()
        return {"path": path, "name": file.name, "is_dir": False, "size": file.stat().st_size,
                "etag": etag, "modified": datetime.fromtimestamp(file.stat().st_mtime, timezone.utc).isoformat()}

    def absent(self, project, path):
        try:
            with storage_errors():
                self.stat(project, path)
        except HTTPException as error:
            if error.status_code == 404:
                return
            raise
        raise HTTPException(409, "同名文件已存在，请使用替换功能")

    def unchanged(self, project, path, etag):
        if not etag:
            raise HTTPException(400, "缺少文件版本，请刷新后重试")
        if self.stat(project, path)["etag"] != etag:
            raise HTTPException(409, "文件已被修改，请刷新后重试")

    def put(self, project, path, stream, size, content_type):
        stream.seek(0)
        if self.backend() == "minio":
            self.client().put_object(self.bucket(), self.key(project, path), stream, size,
                                     content_type=content_type or "application/octet-stream")
        else:
            file = self.local(project, path)
            file.parent.mkdir(parents=True, exist_ok=True)
            # Replace atomically so readers never observe a partially written file.
            import os
            import shutil
            import tempfile
            fd, temporary = tempfile.mkstemp(dir=file.parent)
            try:
                with os.fdopen(fd, "wb") as destination:
                    shutil.copyfileobj(stream, destination)
                os.replace(temporary, file)
            finally:
                Path(temporary).unlink(missing_ok=True)

    def remove(self, project, path):
        if self.backend() == "minio":
            self.client().remove_object(self.bucket(), self.key(project, path))
        else:
            self.local(project, path).unlink()

    def listing(self, project, prefix, search, cursor, limit):
        relative_prefix = f"{prefix}/" if prefix else ""
        items = []
        if self.backend() == "minio":
            project_prefix = f"{project}/"
            iterator = self.client().list_objects(self.bucket(), prefix=project_prefix + relative_prefix,
                                                  recursive=bool(search), start_after=project_prefix + cursor if cursor else None)
            for item in iterator:
                is_dir = item.is_dir or item.object_name.endswith("/")
                path = item.object_name[len(project_prefix):].rstrip("/")
                if not path or path == prefix or path <= cursor:
                    continue
                name = path.rsplit("/", 1)[-1]
                if search.casefold() not in name.casefold():
                    continue
                if search and is_dir:
                    continue
                items.append({"path": path, "name": name, "is_dir": is_dir,
                              "size": 0 if is_dir else item.size,
                              "etag": None if is_dir else item.etag,
                              "modified": item.last_modified.isoformat() if item.last_modified else None})
                if len(items) > limit:
                    break
        else:
            directory = self.local(project, prefix)
            if directory.exists() and not directory.is_dir():
                raise HTTPException(400, "路径不是目录")
            if search:
                candidates = sorted(
                    (file for file in directory.rglob("*")
                     if not file.is_symlink() and file.is_file()),
                    key=lambda file: file.relative_to(directory).as_posix(),
                ) if directory.exists() else []
                for file in candidates:
                    path = (Path(relative_prefix) / file.relative_to(directory)).as_posix()
                    if path <= cursor or search.casefold() not in file.name.casefold():
                        continue
                    items.append(self.stat(project, path))
                    if len(items) > limit:
                        break
            else:
                for file in sorted(directory.iterdir() if directory.exists() else [], key=lambda p: p.name):
                    path = relative_prefix + file.name
                    if file.is_symlink() or path <= cursor:
                        continue
                    items.append({"path": path, "name": file.name, "is_dir": True, "size": 0,
                                  "etag": None, "modified": None} if file.is_dir() else self.stat(project, path))
                    if len(items) > limit:
                        break
        return {"items": items[:limit], "next_cursor": items[limit - 1]["path"] if len(items) > limit else None,
                "prefix": prefix, "project_id": project, "storage_backend": self.backend()}


def _delete_directory(store, project, path):
    _safe_project_name(project)
    safe_path(path, allow_empty=True)
    with _write_lock, storage_errors():
        if store.backend() == "minio":
            prefix = store.key(project, path).rstrip("/") + "/"
            objects = list(store.client().list_objects(store.bucket(), prefix=prefix, recursive=True))
            if not objects:
                raise HTTPException(404, "Folder does not exist")
            if any(not item.object_name.startswith(prefix) for item in objects):
                raise HTTPException(400, "Invalid folder scope")
            for item in objects:
                store.client().remove_object(store.bucket(), item.object_name)
            count = sum(not item.object_name.endswith("/") for item in objects)
        else:
            target = store.local(project, path)
            if not target.is_dir():
                raise HTTPException(404, "Folder does not exist")
            entries = list(target.rglob("*"))
            if any(entry.is_symlink() for entry in entries):
                raise HTTPException(400, "Folders containing symbolic links cannot be deleted")
            count = sum(entry.is_file() for entry in entries)
            import shutil
            shutil.rmtree(target)
    return {"deleted": store.key(project, path).rstrip("/"), "deleted_files": count}


def _safe_project_name(value):
    safe_path(value)
    if "/" in value or len(value) > 80:
        raise HTTPException(400, "Invalid project folder name (maximum 80 characters)")
    return value


def _upload_batch(store, files, paths=None, project_id=None, prefix=""):
    if not files or len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(400, "Select 1 to 50 files per batch")
    if paths is not None and len(paths) != len(files):
        raise HTTPException(400, "Each file must have one relative path")
    results = []
    for index, file in enumerate(files):
        relative = paths[index] if paths is not None else (file.filename or "")
        try:
            relative = safe_path(relative)
            if project_id is None:
                if "/" not in relative:
                    raise HTTPException(400, "Folder upload requires folder/file relative paths")
                target_project, path = relative.split("/", 1)
                _safe_project_name(target_project)
            else:
                target_project = project_id
                if paths is None and "/" in relative:
                    raise HTTPException(400, "Use relative paths for folder uploads")
                path = f"{prefix}/{relative}" if prefix else relative
            file.file.seek(0, 2)
            size = file.file.tell()
            file.file.seek(0)
            if size > MAX_FILE_BYTES:
                raise HTTPException(413, "Single file exceeds 100 MB")
            with _write_lock, storage_errors():
                store.absent(target_project, path)
                store.put(target_project, path, file.file, size, file.content_type)
            results.append({"name": relative, "path": path, "project_id": target_project, "success": True})
        except HTTPException as error:
            results.append({"name": relative, "success": False,
                            "status_code": error.status_code, "error": error.detail})
        finally:
            file.file.close()
    success = sum(row["success"] for row in results)
    return {"results": results, "uploaded": success, "failed": len(results) - success}


class RenameRequest(BaseModel):
    path: str
    new_name: str
    etag: str


class FolderRequest(BaseModel):
    path: str


class DeleteFolderRequest(BaseModel):
    path: str
    confirmation: str


def project_files_router(*, backend, root, client, bucket):
    store = ProjectFiles(backend, root, client, bucket)
    router = APIRouter(prefix="/api/projects/{project_id}/files", tags=["Project files"])

    def project(value):
        safe_path(value)
        if "/" in value or len(value) > 80:
            raise HTTPException(400, "项目编号无效")
        return value

    def upload_size(file):
        file.file.seek(0, 2)
        size = file.file.tell()
        if size > MAX_FILE_BYTES:
            raise HTTPException(413, "单个文件不能超过 100 MB")
        file.file.seek(0)
        return size

    @router.get("")
    def list_files(project_id: str, prefix: str = "", search: str = "", cursor: str = "",
                   limit: int = Query(100, ge=1, le=200)):
        with storage_errors():
            return store.listing(project(project_id), safe_path(prefix, True), search,
                                 safe_path(cursor, True), limit)

    @router.post("")
    def upload_files(project_id: str, prefix: str = "", files: list[UploadFile] | None = File(None),
                     paths: list[str] | None = Form(None)):
        project_id, prefix = project(project_id), safe_path(prefix, True)
        return _upload_batch(store, files, paths, project_id, prefix)

    @router.post("/folders")
    def create_folder(project_id: str, request: FolderRequest):
        project_id, path = project(project_id), safe_path(request.path)
        with _write_lock, storage_errors():
            store.absent(project_id, path)
            if backend() == "minio":
                from io import BytesIO
                client().put_object(bucket(), store.key(project_id, path) + "/", BytesIO(b""), 0)
            else:
                store.local(project_id, path).mkdir(parents=True, exist_ok=True)
        return {"path": path}

    @router.delete("/folders")
    def delete_folder(project_id: str, request: DeleteFolderRequest):
        project_id, path = project(project_id), safe_path(request.path)
        if request.confirmation != path.rsplit("/", 1)[-1]:
            raise HTTPException(400, "Folder name confirmation does not match")
        return _delete_directory(store, project_id, path)

    @router.get("/download")
    def download_file(project_id: str, path: str):
        project_id, path = project(project_id), safe_path(path)
        with storage_errors():
            info = store.stat(project_id, path)
            source = (client().get_object(bucket(), store.key(project_id, path)) if backend() == "minio"
                      else store.local(project_id, path).open("rb"))

        def chunks():
            try:
                while chunk := source.read(1024 * 1024):
                    yield chunk
            finally:
                source.close()
                if hasattr(source, "release_conn"):
                    source.release_conn()

        return StreamingResponse(chunks(), media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename=download; filename*=UTF-8''{quote(info['name'], safe='')}",
            "Content-Length": str(info["size"]), "X-Content-Type-Options": "nosniff"})

    @router.put("")
    def replace_file(project_id: str, path: str, etag: str, file: UploadFile = File(...)):
        project_id, path = project(project_id), safe_path(path)
        try:
            if Path(file.filename or "").suffix.lower() != Path(path).suffix.lower():
                raise HTTPException(400, "替换文件的扩展名必须一致")
            size = upload_size(file)
            with _write_lock, storage_errors():
                store.unchanged(project_id, path, etag)
                store.put(project_id, path, file.file, size, file.content_type)
                return store.stat(project_id, path)
        finally:
            file.file.close()

    @router.patch("")
    def rename_file(project_id: str, request: RenameRequest):
        project_id, path = project(project_id), safe_path(request.path)
        name = safe_path(request.new_name)
        if "/" in name or Path(name).suffix.lower() != Path(path).suffix.lower():
            raise HTTPException(400, "只能修改文件名，不能修改目录或扩展名")
        destination = path.rsplit("/", 1)[0] + "/" + name if "/" in path else name
        if path == destination:
            raise HTTPException(400, "新旧文件名相同")
        with _write_lock, storage_errors():
            store.unchanged(project_id, path, request.etag)
            store.absent(project_id, destination)
            if backend() == "minio":
                from minio.commonconfig import CopySource
                client().copy_object(bucket(), store.key(project_id, destination),
                                     CopySource(bucket(), store.key(project_id, path), match_etag=request.etag))
                # Copy must succeed before deleting the source object.
                store.unchanged(project_id, path, request.etag)
                store.remove(project_id, path)
            else:
                store.local(project_id, path).rename(store.local(project_id, destination))
        return {"path": destination}

    @router.delete("")
    def delete_file(project_id: str, path: str, etag: str):
        project_id, path = project(project_id), safe_path(path)
        with _write_lock, storage_errors():
            store.unchanged(project_id, path, etag)
            store.remove(project_id, path)
        return {"deleted": path}

    return router


def storage_projects_router(*, backend, root, client, bucket):
    """Expose the storage bucket root as a project selector.

    The project file UI starts at the MinIO bucket root so users can choose a
    project before browsing its files. Only first-level directories are
    returned; objects stored directly at the bucket root are intentionally not
    treated as projects.
    """
    router = APIRouter(prefix="/api/storage", tags=["Project files"])

    store = ProjectFiles(backend, root, client, bucket)

    @router.post("/folders/upload")
    def upload_folder(files: list[UploadFile] | None = File(None), paths: list[str] | None = Form(None)):
        if paths is None:
            raise HTTPException(400, "Folder relative paths are required")
        return _upload_batch(store, files, paths)

    @router.post("/projects")
    def create_project(request: FolderRequest):
        name = _safe_project_name(request.path)
        with _write_lock, storage_errors():
            if backend() == "minio":
                if next(iter(client().list_objects(bucket(), prefix=name + "/", recursive=True)), None):
                    raise HTTPException(409, "Project folder already exists")
                from io import BytesIO
                client().put_object(bucket(), name + "/", BytesIO(b""), 0)
            else:
                folder = store.local(name, "")
                if folder.exists():
                    raise HTTPException(409, "Project folder already exists")
                folder.mkdir(parents=True, exist_ok=False)
        return {"project_id": name}

    @router.delete("/projects/{project_id}")
    def delete_project(project_id: str, request: DeleteFolderRequest):
        project_id = _safe_project_name(project_id)
        if request.path != project_id or request.confirmation != project_id:
            raise HTTPException(400, "Project name confirmation does not match")
        return _delete_directory(store, project_id, "")

    @router.get("/projects")
    def list_projects():
        with storage_errors():
            items = []
            if backend() == "minio":
                iterator = client().list_objects(bucket(), prefix="", recursive=False)
                names = set()
                for item in iterator:
                    object_name = str(item.object_name).strip("/")
                    if not object_name or "/" in object_name:
                        continue
                    if not (item.is_dir or str(item.object_name).endswith("/")):
                        continue
                    names.add(object_name)
                for name in sorted(names):
                    items.append({
                        "path": name,
                        "name": name,
                        "is_dir": True,
                        "size": 0,
                        "etag": None,
                        "modified": None,
                    })
                return {"items": items, "bucket": bucket(), "storage_backend": "minio"}

            storage_root = root().resolve()
            storage_root.mkdir(parents=True, exist_ok=True)
            for entry in sorted(storage_root.iterdir(), key=lambda path: path.name):
                if entry.is_dir() and not entry.is_symlink():
                    items.append({
                        "path": entry.name,
                        "name": entry.name,
                        "is_dir": True,
                        "size": 0,
                        "etag": None,
                        "modified": None,
                    })
            return {"items": items, "bucket": None, "storage_backend": "local"}

    return router
