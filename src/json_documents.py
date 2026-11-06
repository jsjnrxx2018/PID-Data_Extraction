"""Canonical JSON documents and extraction views, independent of HTTP/storage."""
from datetime import datetime, timezone
from typing import Any


def build_compatible_extraction(structured: dict, legacy: dict) -> dict:
    """Keep legacy keys while placing the human-facing groups first in JSON output."""
    return build_readable_extraction(structured, legacy)


def _ordered_fields(values: dict[str, Any], preferred_order: tuple[str, ...]) -> dict:
    """Return a normal dict whose insertion order is useful in downloaded JSON."""
    ordered = {key: values[key] for key in preferred_order if key in values}
    ordered.update((key, value) for key, value in values.items() if key not in ordered)
    return ordered


def _ordered_tag_row(row: dict[str, Any]) -> dict:
    return _ordered_fields(row, ("序号", "位号", "PID号", "字段"))


def build_readable_extraction(structured: dict, legacy: dict) -> dict:
    """Build an ordered, Chinese-grouped JSON document without removing legacy keys.

    JSON object order is preserved by Python and ``JSONResponse``.  Keeping the
    original ``source_file``, ``record_count`` and ``records`` keys at the end
    preserves existing API consumers, while the first groups are easier for a
    person to read in a downloaded file.
    """
    detail_rows = [_ordered_tag_row(row) for row in structured.get("关联明细", [])]
    by_tag = {
        row["位号"]: row
        for row in detail_rows
        if row.get("位号")
    }
    public_fields = {
        key: value
        for key, value in structured.items()
        if key not in {"位号", "PID号", "关联明细", "未找到"}
    }
    public_fields = _ordered_fields(
        public_fields,
        ("设备名称", "文档名称", "设计温度", "设计压力", "接口尺寸", "供应商", "型号", "文件编号"),
    )
    source_file = legacy.get("source_file")
    record_count = legacy.get("record_count", 0)
    records = legacy.get("records", [])
    return {
        "文件信息": {
            "文件名": source_file,
            "位号记录数": len(detail_rows),
            "坐标提取记录数": record_count,
        },
        "公共参数": public_fields,
        "按位号": by_tag,
        "关联明细": detail_rows,
        "未找到": structured.get("未找到", []),
        "兼容坐标提取": {
            "说明": "以下 source_file、record_count、records 为旧版坐标提取格式，保留以兼容已有使用方式。",
            "字段记录数": record_count,
        },
        # Legacy root fields intentionally remain available for existing clients.
        "source_file": source_file,
        "record_count": record_count,
        "records": records,
    }


def _public_json_report(document: dict[str, Any]) -> dict[str, Any]:
    """Return the report portion without exposing the parser's internal shape."""
    return {
        "summary": document.get("summary", {}),
        "files": document.get("files", []),
        "deduplication": document.get("deduplication", {}),
    }


def _equipment_rows_from_extracted(project_id: str, source_file: str, extracted: dict[str, Any]) -> list[dict[str, Any]]:
    """Build project JSON equipment rows with the same mapping as Equipment List."""
    from src.equipment_list_writer import (
        DEFAULT_MAPPING,
        has_valid_equipment_identifier,
        load_mapping,
        resolve_value_with_source,
        ensure_equipment_detail_fields,
        finalize_export_value,
    )

    # Normalize legacy/previously saved extraction payloads before applying
    # the Equipment List mapping.  This repairs cases where the canonical
    # item-number field contains a neighboring header but an alias such as
    # ``物料编码`` still contains the real row value.
    ensure_equipment_detail_fields(extracted)
    mapping = load_mapping(DEFAULT_MAPPING)
    columns = mapping.get("columns", {})
    rows: list[dict[str, Any]] = []
    for sequence, detail in enumerate(extracted.get("关联明细") or [], start=1):
        tag_no = detail.get("位号")
        pid_no = detail.get("PID号")
        if not has_valid_equipment_identifier(tag_no) or not has_valid_equipment_identifier(pid_no):
            continue
        context = {
            "detail": detail,
            "public": extracted.get("公共参数") or {},
            "source_file": source_file,
        }
        mapped_fields: dict[str, Any] = {}
        field_sources: dict[str, str | None] = {}
        for column_text, rule in columns.items():
            value, source = resolve_value_with_source(rule, context, sequence, int(column_text))
            if int(column_text) == 3:
                from src.equipment_name_translation import bilingual_equipment_name
                value = bilingual_equipment_name(value)
            column_name = rule.get("name") or column_text
            mapped_fields[column_name] = finalize_export_value(value)
            field_sources[column_name] = source
        rows.append(
            {
                "project_id": project_id,
                "source_file": source_file,
                "sequence": sequence,
                "位号": tag_no,
                "PID号": pid_no,
                "字段": finalize_export_value(detail.get("字段") or {}),
                "equipment_list_fields": mapped_fields,
                "equipment_list_field_sources": field_sources,
            }
        )
    return rows


def _canonical_raw_extraction(
    source_file: str,
    extracted: dict[str, Any],
    equipment_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return the normalized per-file payload used by every public JSON export.

    ``extract_excel`` still returns the parser's internal representation because
    the writer and parser tests use it.  That representation is never serialized
    directly anymore; public JSON only exposes this project-level shape.
    """
    from src.equipment_list_writer import finalize_export_value, strip_removed_equipment_fields

    return {
        "source_file": source_file,
        "status": "parsed",
        "equipment_count": len(equipment_rows),
        "public_fields": finalize_export_value(strip_removed_equipment_fields(extracted.get("公共参数") or {})),
        "equipment": equipment_rows,
        "missing_fields": extracted.get("未找到") or [],
    }


def _unified_json_document(
    project_id: str | None,
    file_id: str,
    extracted_files: list[tuple[str, dict[str, Any]]],
    failed_files: list[dict[str, Any]] | None = None,
    *,
    total_files: int | None = None,
    storage_backend: str = "local",
    storage_prefix: str = "",
    equipment_list: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the canonical project-level JSON envelope for every export path."""
    failed_files = failed_files or []
    files: list[dict[str, Any]] = []
    equipment: list[dict[str, Any]] = []
    raw_extracted: list[dict[str, Any]] = []
    success_count = 0
    parsed_count = 0
    missing_pid_count = 0

    for source_file, extracted in extracted_files:
        parsed_count += 1
        rows = _equipment_rows_from_extracted(project_id, source_file, extracted)
        status = "success" if rows else "missing_pid"
        if rows:
            success_count += 1
        else:
            missing_pid_count += 1
        files.append({
            "source_file": source_file,
            "status": status,
            "equipment_count": len(rows),
        })
        if rows:
            raw_extracted.append(_canonical_raw_extraction(source_file, extracted, rows))
        equipment.extend(rows)

    for failure in failed_files:
        files.append({
            "source_file": failure.get("source_file"),
            "status": "failed",
            "error": failure.get("error", "解析失败"),
            "equipment_count": 0,
        })

    total = total_files if total_files is not None else len(extracted_files) + len(failed_files)
    return {
        "project_id": project_id,
        "file_id": file_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "storage_backend": storage_backend,
        "storage_prefix": storage_prefix,
        "summary": {
            "total_files": total,
            "unique_files": len(extracted_files),
            "duplicate_count": 0,
            "hash_failed_count": 0,
            "parsed_count": parsed_count,
            "success_count": success_count,
            "failed_count": len(failed_files),
            "missing_pid_count": missing_pid_count,
            "equipment_count": len(equipment),
        },
        "files": files,
        "equipment": equipment,
        "deduplication": {
            "method": "none",
            "authoritative_dirs": [],
            "selection": "单文件或上传批次不执行项目目录去重",
            "duplicates": [],
        },
        "raw_extracted": raw_extracted,
        "equipment_list": equipment_list,
    }
