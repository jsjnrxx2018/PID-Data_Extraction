"""
server.py —— Excel 提取、项目汇总与文件仓库后端
启动: python -m uvicorn src.server:app --port 8765
"""
import json
import re
import shutil
import sys
import uuid
import zipfile
import tempfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from extract_colored_excel import extract_by_rules
from valve_parser import parse_valve_workbook
from source_deduplication import deduplicate_sources
from src.config import Config, ROOT
from src.api_models import (
    EquipmentListExportResp,
    BatchJsonExportResp,
    EquipmentJsonExportResp,
    SingleJsonExportResp,
    ProjectJsonExportResp,
)
# Re-export the helpers used by existing scripts and tests.
from src.json_documents import (
    build_compatible_extraction,
    build_readable_extraction,
    _ordered_fields,
    _ordered_tag_row,
    _public_json_report,
    _equipment_rows_from_extracted,
    _canonical_raw_extraction,
    _unified_json_document,
)
from src.file_utils import (
    _safe_upload_name,
    _safe_project_id,
    _is_equipment_file_id,
    _safe_project_subpath,
    _project_excel_suffixes,
    _is_project_source_excel,
    _decoded_zip_member_name,
    _safe_extract_zip,
    _relative_json_path,
    indexed_upload_destination,
)

# ── 配置 ──────────────────────────────────────────
def _resolve_root_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else ROOT / path


cfg = Config()

# ── Excel 提取 ────────────────────────────────────
RULES_DIR = ROOT / "rules"
DEFAULT_RULE = RULES_DIR / "pressure-control-valve.json"

def extract_excel(path: Path) -> dict:
    structured = parse_valve_workbook(path)
    try:
        legacy = extract_by_rules(path, DEFAULT_RULE)
    except Exception:
        legacy = {"source_file": path.name, "record_count": 0, "records": []}
    extracted = build_compatible_extraction(structured, legacy)
    from src.equipment_list_writer import ensure_equipment_detail_fields
    extracted = ensure_equipment_detail_fields(extracted)
    from src.model_fallback import supplement_missing_fields
    return supplement_missing_fields(path, extracted)


# ── 输出与项目存储 ────────────────────────────────
UPLOAD_DIR = ROOT / "uploads"
EQUIPMENT_UPLOAD_DIR = UPLOAD_DIR / "equipment-list"
EQUIPMENT_OUTPUT_DIR = ROOT / "outputs"
EQUIPMENT_DOWNLOAD_FILENAME = "Equipment_List_filled.xlsx"
EQUIPMENT_EXPORTS: dict[str, Path] = {}
BATCH_EQUIPMENT_JSON_UPLOAD_DIR = UPLOAD_DIR / "equipment-json"
EQUIPMENT_JSON_OUTPUT_DIR = ROOT / "outputs"
EQUIPMENT_JSON_DOWNLOAD_PREFIX = "equipment_json"
EQUIPMENT_JSON_EXPORTS: dict[str, Path] = {}
BATCH_JSON_UPLOAD_DIR = UPLOAD_DIR / "batch-json"
BATCH_JSON_OUTPUT_DIR = ROOT / "outputs"
BATCH_JSON_DOWNLOAD_FILENAME = "batch_json_export.zip"
BATCH_JSON_EXPORTS: dict[str, Path] = {}
BATCH_SUMMARY_JSON_EXPORTS: dict[str, Path] = {}
PROJECT_UPLOAD_DIR = UPLOAD_DIR / "projects"
PROJECT_STORAGE_ROOT = _resolve_root_path(cfg.project_storage_root)
PROJECT_JSON_DOWNLOAD_PREFIX = "equipment_json"
# ── FastAPI 应用 ──────────────────────────────────
app = FastAPI(title="数据提取助手")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in cfg.cors_origins.split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}

def _equipment_upload_destination(batch_id: str, index: int, filename: str) -> Path:
    return indexed_upload_destination(EQUIPMENT_UPLOAD_DIR / batch_id, index, filename)


def _equipment_json_upload_destination(batch_id: str, index: int, filename: str) -> Path:
    return indexed_upload_destination(BATCH_EQUIPMENT_JSON_UPLOAD_DIR / batch_id, index, filename)


def _project_upload_destination(project_id: str, file_id: str, index: int, filename: str) -> Path:
    project_id = _safe_project_id(project_id)
    return indexed_upload_destination(PROJECT_UPLOAD_DIR / project_id / file_id, index, filename)


def _new_file_id() -> str:
    """Create a readable, time-bearing ID for an export task."""
    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    return f"{timestamp}_{uuid.uuid4().hex[:8]}"


def _equipment_output_path(file_id: str) -> Path:
    return EQUIPMENT_OUTPUT_DIR / f"Equipment_List_filled_{file_id}.xlsx"


def _equipment_json_output_path(file_id: str) -> Path:
    return EQUIPMENT_JSON_OUTPUT_DIR / f"{EQUIPMENT_JSON_DOWNLOAD_PREFIX}_{file_id}.json"


def _project_storage_backend() -> str:
    backend = cfg.storage_backend.strip().lower() or "local"
    if backend not in {"local", "minio"}:
        raise RuntimeError("STORAGE_BACKEND 仅支持 local 或 minio")
    return backend


def _uses_minio_storage() -> bool:
    return _project_storage_backend() == "minio"


def _project_object_name(project_id: str, *parts: str) -> str:
    project_id = _safe_project_id(project_id)
    clean_parts = [str(part).strip("/\\") for part in parts if str(part).strip("/\\")]
    return "/".join([project_id, *clean_parts])


def _project_local_path(project_id: str, *parts: str) -> Path:
    project_id = _safe_project_id(project_id)
    root = PROJECT_STORAGE_ROOT.resolve()
    path = (root / project_id / Path(*parts)).resolve()
    if path != root and root not in path.parents:
        raise ValueError("项目文件路径不在存储目录内")
    return path


def _minio_client():
    if not cfg.minio_endpoint or not cfg.minio_access_key or not cfg.minio_secret_key:
        raise RuntimeError("MinIO 未配置：请设置 MINIO_ENDPOINT、MINIO_ACCESS_KEY、MINIO_SECRET_KEY")
    try:
        from minio import Minio
    except ImportError as error:
        raise RuntimeError("缺少 MinIO Python SDK：请安装 minio") from error
    client = Minio(
        cfg.minio_endpoint,
        access_key=cfg.minio_access_key,
        secret_key=cfg.minio_secret_key,
        secure=cfg.minio_secure,
    )
    if not client.bucket_exists(cfg.minio_bucket):
        client.make_bucket(cfg.minio_bucket)
    return client


def _store_project_bytes(project_id: str, parts: tuple[str, ...], body: bytes, content_type: str = "application/octet-stream") -> dict[str, str]:
    object_name = _project_object_name(project_id, *parts)
    if _uses_minio_storage():
        client = _minio_client()
        client.put_object(
            cfg.minio_bucket,
            object_name,
            BytesIO(body),
            length=len(body),
            content_type=content_type,
        )
        return {"backend": "minio", "bucket": cfg.minio_bucket, "object": object_name}

    path = _project_local_path(project_id, *parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return {"backend": "local", "path": str(path), "object": object_name}


def _store_project_file(project_id: str, parts: tuple[str, ...], source_path: Path, content_type: str = "application/octet-stream") -> dict[str, str]:
    object_name = _project_object_name(project_id, *parts)
    if _uses_minio_storage():
        client = _minio_client()
        client.fput_object(cfg.minio_bucket, object_name, str(source_path), content_type=content_type)
        return {"backend": "minio", "bucket": cfg.minio_bucket, "object": object_name}

    path = _project_local_path(project_id, *parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, path)
    return {"backend": "local", "path": str(path), "object": object_name}


def _read_project_bytes(project_id: str, parts: tuple[str, ...]) -> bytes:
    if _uses_minio_storage():
        client = _minio_client()
        response = client.get_object(cfg.minio_bucket, _project_object_name(project_id, *parts))
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    path = _project_local_path(project_id, *parts)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(path)
    return path.read_bytes()


def _project_json_filename(file_id: str) -> str:
    return f"{PROJECT_JSON_DOWNLOAD_PREFIX}_{file_id}.json"


def _project_json_parts(file_id: str) -> tuple[str, str]:
    return ("json", _project_json_filename(file_id))


def _project_latest_json_parts() -> tuple[str, str]:
    return ("json", "latest_equipment.json")


def _project_equipment_list_filename(file_id: str) -> str:
    return f"Equipment_List_filled_{file_id}.xlsx"


def _project_equipment_list_parts(file_id: str) -> tuple[str, str]:
    return ("outputs", _project_equipment_list_filename(file_id))


def _latest_project_equipment_list_file_id(project_id: str) -> str:
    """Find the newest project Equipment List in MinIO outputs."""
    if not _uses_minio_storage():
        raise RuntimeError("最新项目 Equipment List 仅支持从 MinIO 获取")

    filename_pattern = re.compile(r"^Equipment_List_filled_(.+)\.xlsx$")
    timestamp_id_pattern = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{8}$")
    prefix = _project_object_name(project_id, "outputs") + "/"
    candidates: list[tuple[tuple[Any, ...], str]] = []
    client = _minio_client()

    for obj in client.list_objects(cfg.minio_bucket, prefix=prefix, recursive=True):
        object_name = getattr(obj, "object_name", "")
        if not object_name.startswith(prefix):
            continue
        filename = object_name[len(prefix):]
        if "/" in filename:
            continue
        match = filename_pattern.fullmatch(filename)
        if not match:
            continue
        file_id = match.group(1)
        if timestamp_id_pattern.fullmatch(file_id):
            sort_key = (1, file_id)
        else:
            modified = getattr(obj, "last_modified", None)
            modified_timestamp = modified.timestamp() if modified is not None else 0
            sort_key = (0, modified_timestamp, file_id)
        candidates.append((sort_key, file_id))

    if not candidates:
        raise FileNotFoundError(f"项目 {project_id} 暂无 Equipment List 汇总")
    return max(candidates)[1]


def _generate_project_equipment_list(
    project_id: str,
    file_id: str,
    extractions: list[tuple[Path, dict[str, Any]]],
) -> dict[str, str] | None:
    if not extractions:
        return None
    from src.equipment_list_writer import (
        DEFAULT_MAPPING,
        DEFAULT_TEMPLATE,
        write_equipment_list_from_extractions,
    )

    with tempfile.TemporaryDirectory(prefix=f"project-equipment-list-{file_id}-") as temp_dir:
        output_path = Path(temp_dir) / _project_equipment_list_filename(file_id)
        result = write_equipment_list_from_extractions(
            extractions,
            DEFAULT_TEMPLATE,
            output_path,
            DEFAULT_MAPPING,
        )
        if result.written_rows <= 0:
            return None
        return _store_project_file(
            project_id,
            _project_equipment_list_parts(file_id),
            output_path,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


def _project_storage_scan_prefix(project_id: str, source_prefix: str | None = None) -> str:
    project_id = _safe_project_id(project_id)
    prefix = _safe_project_subpath(source_prefix)
    return f"{project_id}/" if not prefix else f"{project_id}/{prefix}/"


def _project_relative_object_name(project_id: str, object_name: str) -> str:
    prefix = f"{_safe_project_id(project_id)}/"
    if not object_name.startswith(prefix):
        raise ValueError("对象不属于当前项目")
    relative = object_name[len(prefix):].lstrip("/")
    if not relative:
        raise ValueError("对象路径为空")
    return relative


def _batch_json_output_path(file_id: str) -> Path:
    return BATCH_JSON_OUTPUT_DIR / f"batch_json_export_{file_id}.zip"


def _batch_summary_json_output_path(file_id: str) -> Path:
    return BATCH_JSON_OUTPUT_DIR / f"batch_json_summary_{file_id}.json"


def _create_batch_json_export(source_root: Path, output_zip: Path, batch_id: str = "batch") -> dict[str, Any]:
    excel_suffixes = {".xls", ".xlsx", ".xlsm"}
    excel_files = sorted(path for path in source_root.rglob("*") if path.is_file() and path.suffix.lower() in excel_suffixes)
    if not excel_files:
        raise ValueError("ZIP 中没有找到 Excel 文件")

    json_root = source_root.parent / "json"
    if json_root.exists():
        shutil.rmtree(json_root)
    json_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "summary": {
            "total_files": len(excel_files),
            "success_count": 0,
            "failed_count": 0,
        },
        "successes": [],
        "failures": [],
    }

    for excel_path in excel_files:
        relative_source = excel_path.relative_to(source_root).as_posix()
        json_relative = _relative_json_path(excel_path, source_root)
        json_path = json_root / json_relative
        try:
            extracted = extract_excel(excel_path)
            document = _unified_json_document(
                None,
                f"{batch_id}:{relative_source}",
                [(relative_source, extracted)],
            )
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
            report["summary"]["success_count"] += 1
            report["successes"].append(
                {
                    "source_file": relative_source,
                    "json_file": json_relative.as_posix(),
                }
            )
        except Exception as error:
            report["summary"]["failed_count"] += 1
            report["failures"].append(
                {
                    "source_file": relative_source,
                    "error": str(error),
                }
            )

    if report["summary"]["success_count"] == 0:
        return report

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(json_root.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(json_root).as_posix())
    return report


def _create_equipment_json_export(
    source_paths: list[Path], output_path: Path, *, extract_workbook=None,
) -> dict[str, Any]:
    excel_suffixes = {".xls", ".xlsx", ".xlsm"}
    failures: list[dict[str, Any]] = []
    successful_extractions: list[tuple[str, dict[str, Any]]] = []
    for excel_path in source_paths:
        if excel_path.suffix.lower() not in excel_suffixes:
            failures.append({"source_file": excel_path.name, "error": f"不支持 {excel_path.suffix.lower()}"})
            continue
        try:
            extracted = (extract_workbook or extract_excel)(excel_path)
        except Exception as error:
            failures.append({"source_file": excel_path.name, "error": str(error)})
            continue
        successful_extractions.append((excel_path.name, extracted))

    if not successful_extractions:
        raise ValueError("没有成功解析任何 Excel 文件")

    document = _unified_json_document(
        None,
        output_path.stem.removeprefix("equipment_json_"),
        successful_extractions,
        failures,
        total_files=len(source_paths),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return document


def _create_project_json_export(project_id: str, file_id: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
    project_id = _safe_project_id(project_id)
    total_files = len(sources)
    preferred_dirs = cfg.project_authoritative_dirs.get(project_id, [])
    sources, duplicates, hash_failures = deduplicate_sources(sources, preferred_dirs)
    created_at = datetime.now(timezone.utc).isoformat()
    files: list[dict[str, Any]] = []
    equipment: list[dict[str, Any]] = []
    raw_extracted: list[dict[str, Any]] = []
    qualified_extractions: list[tuple[Path, dict[str, Any]]] = []
    parsed_count = 0
    success_count = 0
    failed_count = len(hash_failures)
    missing_pid_count = 0

    for source in sources:
        source_file = str(source["source_file"])
        source_path = Path(source["path"])
        raw_ref = source.get("raw_ref")
        fingerprint = {key: source[key] for key in ('sha256', 'size_bytes')}
        try:
            extracted = extract_excel(source_path)
            parsed_count += 1
            file_equipment = _equipment_rows_from_extracted(project_id, source_file, extracted)
            if not file_equipment:
                missing_pid_count += 1
                files.append(
                    {
                        "source_file": source_file,
                        "status": "missing_pid",
                        **fingerprint,
                        "reason": "未解析到 PID号",
                        "raw_ref": raw_ref,
                        "equipment_count": 0,
                    }
                )
                continue

            # Only files that pass the same tag/PID filter as Equipment List
            # are retained as cleaned Excel files and receive a JSON document.
            cleaned_ref = _store_project_file(
                project_id,
                ("cleaned", file_id, source_file),
                source_path,
                "application/vnd.ms-excel",
            )
            qualified_extractions.append((source_path, extracted))
            canonical_file_document = _unified_json_document(
                project_id,
                f"{file_id}:{source_file}",
                [(source_file, extracted)],
                total_files=1,
                storage_backend=_project_storage_backend(),
                storage_prefix=_project_object_name(project_id),
            )
            canonical_file_document["files"][0].update(
                {
                    "raw_ref": raw_ref,
                    **fingerprint,
                    "cleaned_ref": cleaned_ref,
                }
            )
            json_body = json.dumps(canonical_file_document, ensure_ascii=False, indent=2, default=str) + "\n"
            json_ref = _store_project_bytes(
                project_id,
                ("json", file_id, str(Path(source_file).with_name(f"{Path(source_file).stem}_extracted.json")).replace('\\', '/')),
                json_body.encode("utf-8"),
                "application/json",
            )
            raw_extracted.append(_canonical_raw_extraction(source_file, extracted, file_equipment))
            success_count += 1
            equipment.extend(file_equipment)
            files.append(
                {
                    "source_file": source_file,
                    "status": "success",
                    "raw_ref": raw_ref,
                    **fingerprint,
                    "cleaned_ref": cleaned_ref,
                    "json_ref": json_ref,
                    "equipment_count": len(file_equipment),
                }
            )
        except Exception as error:
            failed_count += 1
            files.append(
                {
                    "source_file": source_file,
                    "status": "failed",
                    "raw_ref": raw_ref,
                    **fingerprint,
                    "error": str(error),
                }
            )

    files.extend(duplicates)
    files.extend(hash_failures)
    equipment_list_ref = _generate_project_equipment_list(
        project_id,
        file_id,
        qualified_extractions,
    )
    document = {
        "project_id": project_id,
        "file_id": file_id,
        "created_at": created_at,
        "storage_backend": _project_storage_backend(),
        "storage_prefix": _project_object_name(project_id),
        "summary": {
            "total_files": total_files,
            "unique_files": len(sources),
            "duplicate_count": len(duplicates),
            "hash_failed_count": len(hash_failures),
            "parsed_count": parsed_count,
            "success_count": success_count,
            "failed_count": failed_count,
            "missing_pid_count": missing_pid_count,
            "equipment_count": len(equipment),
        },
        "files": files,
        "equipment": equipment,
        "deduplication": {"method": "sha256", "authoritative_dirs": preferred_dirs,
                          "selection": "指定目录优先，其次分类目录优先于00 收集的Excel；其余按路径层级及名称稳定选择",
                          "duplicates": duplicates},
        "raw_extracted": raw_extracted,
        "equipment_list": {
            "filename": _project_equipment_list_filename(file_id),
            "storage_ref": equipment_list_ref,
        } if equipment_list_ref else None,
    }
    body = json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n"
    _store_project_bytes(project_id, _project_json_parts(file_id), body.encode("utf-8"), "application/json")
    _store_project_bytes(project_id, _project_latest_json_parts(), body.encode("utf-8"), "application/json")
    return document


def _list_project_source_objects(project_id: str, source_prefix: str | None = None) -> list[str]:
    if not _uses_minio_storage():
        raise RuntimeError("仅在 MinIO 存储模式下支持自动扫描")
    client = _minio_client()
    prefix = _project_storage_scan_prefix(project_id, source_prefix)
    objects: list[str] = []
    for obj in client.list_objects(cfg.minio_bucket, prefix=prefix, recursive=True):
        name = getattr(obj, "object_name", "")
        if not name or name.endswith("/"):
            continue
        try:
            relative = _project_relative_object_name(project_id, name)
        except ValueError:
            continue
        if _is_project_source_excel(relative):
            objects.append(name)
    return sorted(objects)


def _export_project_json_from_storage(project_id: str, source_prefix: str | None = None) -> dict[str, Any]:
    project_id = _safe_project_id(project_id)
    file_id = _new_file_id()
    object_names = _list_project_source_objects(project_id, source_prefix)
    if not object_names:
        raise ValueError("未找到可处理的 Excel 文件")

    with tempfile.TemporaryDirectory(prefix=f"project-json-{file_id}-") as temp_dir:
        temp_root = Path(temp_dir)
        saved_sources: list[dict[str, Any]] = []
        for index, object_name in enumerate(object_names, start=1):
            relative = _project_relative_object_name(project_id, object_name)
            filename = Path(relative).name
            raw_bytes = _read_project_bytes(project_id, (relative,))
            source_path = temp_root / f"{index:04d}_{filename}"
            source_path.write_bytes(raw_bytes)
            raw_ref = {"backend": _project_storage_backend(), "bucket": cfg.minio_bucket, "object": object_name} if _uses_minio_storage() else {"backend": "local", "path": str(source_path), "object": object_name}
            saved_sources.append(
                {
                    "source_file": relative,
                    "path": source_path,
                    "raw_ref": raw_ref,
                }
            )

        document = _create_project_json_export(project_id, file_id, saved_sources)

    return {
        "document": document,
        "file_id": file_id,
        "source_prefix": source_prefix or "",
        "source_files": len(object_names),
    }


@app.post("/api/batch-json/export", response_model=BatchJsonExportResp)
async def export_batch_json(file: UploadFile | None = File(None)):
    if file is None or not file.filename:
        raise HTTPException(400, "请上传 ZIP 文件")
    try:
        filename = _safe_upload_name(file.filename)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    if Path(filename).suffix.lower() != ".zip":
        raise HTTPException(400, "仅支持 .zip 文件")

    body = await file.read()
    if len(body) > 200 * 1024 * 1024:
        raise HTTPException(400, "文件超过200MB")

    file_id = _new_file_id()
    batch_root = BATCH_JSON_UPLOAD_DIR / file_id
    source_root = batch_root / "source"
    zip_path = batch_root / filename
    output_path = _batch_json_output_path(file_id)

    try:
        batch_root.mkdir(parents=True, exist_ok=True)
        zip_path.write_bytes(body)
        _safe_extract_zip(zip_path, source_root)
        report = await run_in_threadpool(_create_batch_json_export, source_root, output_path, file_id)
    except ValueError as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, str(error)) from error
    except Exception as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, f"批量导出 JSON 失败：{error}") from error

    if report["summary"]["success_count"] == 0 and report["summary"]["failed_count"] > 0:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, detail={
            "message": "全部文件解析失败，未生成可下载结果",
            "report": report,
        })

    BATCH_JSON_EXPORTS[file_id] = output_path
    return BatchJsonExportResp(
        file_id=file_id,
        filename=BATCH_JSON_DOWNLOAD_FILENAME,
        download_url=f"/api/batch-json/download/{file_id}",
        report=report,
    )


@app.get("/api/batch-json/download/{file_id}")
async def download_batch_json(file_id: str):
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "文件不存在")
    output_root = BATCH_JSON_OUTPUT_DIR.resolve()
    path = (BATCH_JSON_EXPORTS.get(file_id) or _batch_json_output_path(file_id)).resolve()
    if path.parent != output_root or not path.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        path,
        media_type="application/zip",
        filename=BATCH_JSON_DOWNLOAD_FILENAME,
    )


@app.post("/api/equipment-json/export", response_model=EquipmentJsonExportResp)
async def export_equipment_json(files: list[UploadFile] | None = File(None)):
    if not files:
        raise HTTPException(400, "请上传至少一个 Excel 文件")

    file_id = _new_file_id()
    upload_dir = BATCH_EQUIPMENT_JSON_UPLOAD_DIR / file_id
    saved_paths: list[Path] = []

    for index, file in enumerate(files, start=1):
        if not file.filename:
            raise HTTPException(400, "文件名为空")
        try:
            filename = _safe_upload_name(file.filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        ext = Path(filename).suffix.lower()
        if ext not in (".xls", ".xlsx", ".xlsm"):
            raise HTTPException(400, f"不支持 {ext}")

        body = await file.read()
        if len(body) > 50 * 1024 * 1024:
            raise HTTPException(400, "文件超过50MB")

        upload_dir.mkdir(parents=True, exist_ok=True)
        try:
            path = _equipment_json_upload_destination(file_id, index, filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        path.write_bytes(body)
        saved_paths.append(path)

    output_path = _equipment_json_output_path(file_id)
    summary: dict[str, Any] = {}

    def generate() -> None:
        document = _create_equipment_json_export(saved_paths, output_path)
        report = _public_json_report(document)
        summary["report"] = report
        summary["success_files"] = report["summary"].get("success_count", 0)
        summary["failed_files"] = report["summary"].get("failed_count", 0)

    try:
        await run_in_threadpool(generate)
    except Exception as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, f"生成 JSON 失败：{error}") from error

    if summary.get("success_files", 0) == 0:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, "没有成功解析任何 Excel 文件")

    EQUIPMENT_JSON_EXPORTS[file_id] = output_path
    return EquipmentJsonExportResp(
        file_id=file_id,
        filename=f"{EQUIPMENT_JSON_DOWNLOAD_PREFIX}_{file_id}.json",
        download_url=f"/api/equipment-json/download/{file_id}",
        uploaded_files=len(saved_paths),
        success_files=summary.get("success_files", 0),
        failed_files=summary.get("failed_files", 0),
        report=summary.get("report", {}),
    )


@app.get("/api/equipment-json/download/{file_id}")
async def download_equipment_json(file_id: str):
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "文件不存在")
    output_root = EQUIPMENT_JSON_OUTPUT_DIR.resolve()
    path = (EQUIPMENT_JSON_EXPORTS.get(file_id) or _equipment_json_output_path(file_id)).resolve()
    if path.parent != output_root or not path.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"{EQUIPMENT_JSON_DOWNLOAD_PREFIX}_{file_id}.json",
    )


def _create_batch_summary_json_export(source_root: Path, output_path: Path, batch_id: str) -> dict[str, Any]:
    excel_suffixes = {".xls", ".xlsx", ".xlsm"}
    excel_files = sorted(path for path in source_root.rglob("*") if path.is_file() and path.suffix.lower() in excel_suffixes)
    if not excel_files:
        raise ValueError("ZIP archive contains no Excel files")
    extracted_files = []
    failures = []
    for excel_path in excel_files:
        relative_source = excel_path.relative_to(source_root).as_posix()
        try:
            extracted_files.append((relative_source, extract_excel(excel_path)))
        except Exception as error:
            failures.append({"source_file": relative_source, "error": str(error)})
    document = _unified_json_document(None, batch_id, extracted_files, failures, total_files=len(excel_files))
    if not extracted_files:
        return document

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return document


@app.post("/api/batch-json/export-summary", response_model=BatchJsonExportResp)
async def export_batch_json_summary(file: UploadFile | None = File(None)):
    if file is None or not file.filename:
        raise HTTPException(400, "Upload a ZIP file")
    try:
        filename = _safe_upload_name(file.filename)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    if Path(filename).suffix.lower() != ".zip":
        raise HTTPException(400, "Only .zip files are supported")
    body = await file.read()
    if len(body) > 200 * 1024 * 1024:
        raise HTTPException(400, "ZIP file exceeds 200 MB")
    file_id = _new_file_id()
    batch_root = BATCH_JSON_UPLOAD_DIR / file_id
    source_root = batch_root / "source"
    output_path = _batch_summary_json_output_path(file_id)
    try:
        batch_root.mkdir(parents=True, exist_ok=True)
        zip_path = batch_root / filename
        zip_path.write_bytes(body)
        _safe_extract_zip(zip_path, source_root)
        document = await run_in_threadpool(_create_batch_summary_json_export, source_root, output_path, file_id)
    except ValueError as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, str(error)) from error
    except Exception as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, f"Failed to export summary JSON: {error}") from error
    report = {
        "summary": document.get("summary", {}),
        "files": document.get("files", []),
        "failures": [
            {"source_file": item.get("source_file"), "error": item.get("error", "解析失败")}
            for item in document.get("files", [])
            if item.get("status") == "failed"
        ],
    }
    if report["summary"]["parsed_count"] == 0 and report["summary"]["failed_count"] > 0:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, detail={
            "message": "全部文件解析失败，未生成可下载结果",
            "report": report,
        })

    BATCH_SUMMARY_JSON_EXPORTS[file_id] = output_path
    return BatchJsonExportResp(file_id=file_id, filename=output_path.name,
        download_url=f"/api/batch-json/summary/download/{file_id}",
        report=report)


@app.get("/api/batch-json/summary/download/{file_id}")
async def download_batch_json_summary(file_id: str):
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "File not found")
    output_root = BATCH_JSON_OUTPUT_DIR.resolve()
    path = (BATCH_SUMMARY_JSON_EXPORTS.get(file_id) or _batch_summary_json_output_path(file_id)).resolve()
    if path.parent != output_root or not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="application/json", filename=path.name)


@app.post("/api/single-json/export", response_model=SingleJsonExportResp)
async def export_single_json(file: UploadFile = File(...)):
    """Parse one Excel with local rules and return the unified JSON document."""
    if not file.filename:
        raise HTTPException(400, "文件名为空")
    try:
        filename = _safe_upload_name(file.filename)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error

    if Path(filename).suffix.lower() not in {".xls", ".xlsx", ".xlsm"}:
        raise HTTPException(400, "仅支持 .xls、.xlsx、.xlsm 文件")

    body = await file.read()
    if len(body) > 50 * 1024 * 1024:
        raise HTTPException(400, "文件超过50MB")

    file_id = _new_file_id()
    upload_dir = BATCH_EQUIPMENT_JSON_UPLOAD_DIR / "single" / file_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    source_path = (upload_dir / filename).resolve()
    if source_path.parent != upload_dir.resolve():
        raise HTTPException(400, "文件名不安全")
    source_path.write_bytes(body)

    output_path = _equipment_json_output_path(file_id)
    try:
        document = await run_in_threadpool(
            _create_equipment_json_export,
            [source_path],
            output_path,
        )
    except Exception as error:
        output_path.unlink(missing_ok=True)
        raise HTTPException(400, f"生成 JSON 失败：{error}") from error

    EQUIPMENT_JSON_EXPORTS[file_id] = output_path
    return SingleJsonExportResp(
        file_id=file_id,
        filename=f"{EQUIPMENT_JSON_DOWNLOAD_PREFIX}_{file_id}.json",
        download_url=f"/api/equipment-json/download/{file_id}",
        source_filename=file.filename,
        summary=document["summary"],
    )


@app.post("/api/projects/{project_id}/json/export", response_model=ProjectJsonExportResp)
async def export_project_json(project_id: str, files: list[UploadFile] | None = File(None)):
    try:
        project_id = _safe_project_id(project_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    if not files:
        raise HTTPException(400, "请上传至少一个 Excel 文件")

    file_id = _new_file_id()
    saved_sources: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for index, file in enumerate(files, start=1):
        if not file.filename:
            raise HTTPException(400, "文件名为空")
        try:
            filename = _safe_upload_name(file.filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        ext = Path(filename).suffix.lower()
        if ext not in (".xls", ".xlsx", ".xlsm"):
            raise HTTPException(400, f"不支持 {ext}")

        body = await file.read()
        if len(body) > 50 * 1024 * 1024:
            raise HTTPException(400, "文件超过50MB")

        try:
            path = _project_upload_destination(project_id, file_id, index, filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        source_name = filename if filename not in used_names else f"__uploads__/{index:04d}/{filename}"
        used_names.add(filename)
        raw_ref = _store_project_file(
            project_id,
            ("raw", file_id, source_name),
            path,
            file.content_type or "application/vnd.ms-excel",
        )
        saved_sources.append(
            {
                "source_file": source_name,
                "path": path,
                "raw_ref": raw_ref,
            }
        )

    try:
        document = await run_in_threadpool(_create_project_json_export, project_id, file_id, saved_sources)
    except Exception as error:
        raise HTTPException(400, f"项目 JSON 导出失败：{error}") from error

    summary = document.get("summary", {})
    return ProjectJsonExportResp(
        project_id=project_id,
        file_id=file_id,
        filename=_project_json_filename(file_id),
        download_url=f"/api/projects/{quote(project_id)}/json/download/{file_id}",
        latest_url=f"/api/projects/{quote(project_id)}/equipment/latest",
        equipment_list_filename=(
            _project_equipment_list_filename(file_id)
            if document.get("equipment_list") else None
        ),
        equipment_list_download_url=(
            f"/api/projects/{quote(project_id)}/equipment-list/download/{file_id}"
            if document.get("equipment_list") else None
        ),
        equipment_list_latest_url=(
            f"/api/projects/{quote(project_id)}/equipment-list/latest"
            if document.get("equipment_list") else None
        ),
        uploaded_files=len(saved_sources),
        success_files=summary.get("success_count", 0),
        failed_files=summary.get("failed_count", 0),
        missing_pid_files=summary.get("missing_pid_count", 0),
        equipment_count=summary.get("equipment_count", 0),
        storage_backend=_project_storage_backend(),
        storage_prefix=_project_object_name(project_id),
        report={
            "summary": summary,
            "files": document.get("files", []),
            "deduplication": document.get("deduplication", {}),
        },
    )


@app.post("/api/projects/{project_id}/json/export-from-storage", response_model=ProjectJsonExportResp)
async def export_project_json_from_storage(project_id: str, source_prefix: str | None = None):
    try:
        project_id = _safe_project_id(project_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    try:
        result = await run_in_threadpool(_export_project_json_from_storage, project_id, source_prefix)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except Exception as error:
        raise HTTPException(400, f"项目 JSON 导出失败：{error}") from error

    document = result["document"]
    summary = document.get("summary", {})
    return ProjectJsonExportResp(
        project_id=project_id,
        file_id=result["file_id"],
        filename=_project_json_filename(result["file_id"]),
        download_url=f"/api/projects/{quote(project_id)}/json/download/{result['file_id']}",
        latest_url=f"/api/projects/{quote(project_id)}/equipment/latest",
        equipment_list_filename=(
            _project_equipment_list_filename(result["file_id"])
            if document.get("equipment_list") else None
        ),
        equipment_list_download_url=(
            f"/api/projects/{quote(project_id)}/equipment-list/download/{result['file_id']}"
            if document.get("equipment_list") else None
        ),
        equipment_list_latest_url=(
            f"/api/projects/{quote(project_id)}/equipment-list/latest"
            if document.get("equipment_list") else None
        ),
        source_prefix=result["source_prefix"],
        source_files=result["source_files"],
        uploaded_files=result["source_files"],
        success_files=summary.get("success_count", 0),
        failed_files=summary.get("failed_count", 0),
        missing_pid_files=summary.get("missing_pid_count", 0),
        equipment_count=summary.get("equipment_count", 0),
        storage_backend=_project_storage_backend(),
        storage_prefix=_project_object_name(project_id),
        report={
            "summary": summary,
            "files": document.get("files", []),
            "deduplication": document.get("deduplication", {}),
        },
    )


# Storage lookups and reads are synchronous. Keep these download endpoints as
# regular functions so FastAPI runs the entire operation in its worker pool.
@app.get("/api/projects/{project_id}/equipment-list/download/{file_id}")
def download_project_equipment_list(project_id: str, file_id: str):
    try:
        project_id = _safe_project_id(project_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "文件不存在")
    try:
        body = _read_project_bytes(project_id, _project_equipment_list_parts(file_id))
    except Exception as error:
        raise HTTPException(404, "文件不存在") from error
    return Response(
        content=body,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_project_equipment_list_filename(file_id)}"'
            )
        },
    )


@app.get("/api/projects/{project_id}/equipment-list/latest")
def download_latest_project_equipment_list(project_id: str):
    try:
        project_id = _safe_project_id(project_id)
        file_id = _latest_project_equipment_list_file_id(project_id)
        body = _read_project_bytes(project_id, _project_equipment_list_parts(file_id))
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        raise HTTPException(404, "项目暂无可用 Equipment List 汇总") from error
    return Response(
        content=body,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_project_equipment_list_filename(file_id)}"'
            )
        },
    )


@app.get("/api/projects/{project_id}/json/download/{file_id}")
def download_project_json(project_id: str, file_id: str):
    try:
        project_id = _safe_project_id(project_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "文件不存在")
    try:
        body = _read_project_bytes(project_id, _project_json_parts(file_id))
    except Exception as error:
        raise HTTPException(404, "文件不存在") from error
    filename = _project_json_filename(file_id)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@app.get("/api/projects/{project_id}/equipment/latest")
def latest_project_equipment(project_id: str):
    try:
        project_id = _safe_project_id(project_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    try:
        body = _read_project_bytes(project_id, _project_latest_json_parts())
    except Exception as error:
        raise HTTPException(404, "项目暂无可用 JSON 结果") from error
    return Response(
        content=json.dumps(json.loads(body.decode("utf-8")), ensure_ascii=False, indent=2) + "\n",
        media_type="application/json",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/api/equipment-list/export", response_model=EquipmentListExportResp)
async def export_equipment_list(files: list[UploadFile] | None = File(None)):
    if not files:
        raise HTTPException(400, "请上传至少一个 Excel 文件")

    file_id = _new_file_id()
    upload_dir = EQUIPMENT_UPLOAD_DIR / file_id
    saved_paths: list[Path] = []

    for index, file in enumerate(files, start=1):
        if not file.filename:
            raise HTTPException(400, "文件名为空")
        try:
            filename = _safe_upload_name(file.filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        ext = Path(filename).suffix.lower()
        if ext not in (".xls", ".xlsx", ".xlsm"):
            raise HTTPException(400, f"不支持 {ext}")
        body = await file.read()
        if len(body) > 50 * 1024 * 1024:
            raise HTTPException(400, "文件超过50MB")

        upload_dir.mkdir(parents=True, exist_ok=True)
        try:
            path = _equipment_upload_destination(file_id, index, filename)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        path.write_bytes(body)
        saved_paths.append(path)

    output_path = _equipment_output_path(file_id)
    json_output_path = _equipment_json_output_path(file_id)

    summary: dict[str, Any] = {}

    def generate() -> None:
        from src.equipment_list_writer import DEFAULT_MAPPING, DEFAULT_TEMPLATE, write_equipment_list_from_files

        extractions: dict[Path, dict[str, Any]] = {}
        errors: dict[Path, Exception] = {}

        def extract_once(path: Path) -> dict[str, Any]:
            if path in errors:
                raise errors[path]
            if path not in extractions:
                try:
                    extractions[path] = extract_excel(path)
                except Exception as error:
                    errors[path] = error
                    raise
            return extractions[path]

        result = write_equipment_list_from_files(
            saved_paths, DEFAULT_TEMPLATE, output_path, DEFAULT_MAPPING, extract_workbook=extract_once,
        )
        report = result.report
        summary["source_files"] = result.source_files
        summary["written_rows"] = result.written_rows
        summary["report"] = {
            "summary": report.get("summary", {}),
            "files_without_tag_or_pid": report.get("files_without_tag_or_pid", []),
            "failed_files": report.get("failed_files", []),
            "excluded_files": report.get("excluded_files", []),
            "column_fill_rates": report.get("column_fill_rates", {}),
        }
        _create_equipment_json_export(saved_paths, json_output_path, extract_workbook=extract_once)

    try:
        await run_in_threadpool(generate)
    except Exception as error:
        output_path.unlink(missing_ok=True)
        json_output_path.unlink(missing_ok=True)
        raise HTTPException(400, f"生成 Equipment List 失败：{error}") from error

    if summary.get("written_rows", 0) == 0:
        output_path.unlink(missing_ok=True)
        json_output_path.unlink(missing_ok=True)
        raise HTTPException(
            400,
            "No Equipment List rows found. Please upload valve datasheets containing Tag No. and PID No.",
        )


    EQUIPMENT_EXPORTS[file_id] = output_path
    EQUIPMENT_JSON_EXPORTS[file_id] = json_output_path
    return EquipmentListExportResp(
        file_id=file_id,
        filename=EQUIPMENT_DOWNLOAD_FILENAME,
        download_url=f"/api/equipment-list/download/{file_id}",
        json_filename=f"{EQUIPMENT_JSON_DOWNLOAD_PREFIX}_{file_id}.json",
        json_download_url=f"/api/equipment-json/download/{file_id}",
        uploaded_files=len(saved_paths),
        source_files=summary.get("source_files", 0),
        written_rows=summary.get("written_rows", 0),
        report=summary.get("report", {}),
    )


@app.get("/api/equipment-list/download/{file_id}")
async def download_equipment_list(file_id: str):
    if not _is_equipment_file_id(file_id):
        raise HTTPException(404, "文件不存在")
    output_root = EQUIPMENT_OUTPUT_DIR.resolve()
    path = (EQUIPMENT_EXPORTS.get(file_id) or _equipment_output_path(file_id)).resolve()
    if path.parent != output_root or not path.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=EQUIPMENT_DOWNLOAD_FILENAME,
    )

from src.project_files import project_files_router, storage_projects_router

app.include_router(storage_projects_router(
    backend=_project_storage_backend,
    root=lambda: PROJECT_STORAGE_ROOT,
    client=lambda: _minio_client(),
    bucket=lambda: cfg.minio_bucket,
))

app.include_router(project_files_router(
    backend=_project_storage_backend,
    root=lambda: PROJECT_STORAGE_ROOT,
    client=_minio_client,
    bucket=lambda: cfg.minio_bucket,
))

# 启动
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
