import json
from pathlib import Path

from src import server


def _extracted(name: str) -> dict:
    return {
        "文件信息": {"文件名": name, "位号记录数": 1, "坐标提取记录数": 0},
        "公共参数": {},
        "按位号": {},
        "关联明细": [{"序号": 1, "位号": "FC-001", "PID号": "PID-001", "字段": {}}],
        "未找到": [],
        "source_file": name,
        "record_count": 0,
        "records": [],
    }


def test_equipment_json_export_uses_project_envelope_and_nulls(tmp_path, monkeypatch):
    source = tmp_path / "filter.xls"
    source.write_bytes(b"excel")
    monkeypatch.setattr(server, "extract_excel", lambda path: _extracted(path.name))

    output = tmp_path / "equipment_json_20260930_test.json"
    document = server._create_equipment_json_export([source], output)

    assert set(document) == {
        "project_id", "file_id", "created_at", "storage_backend", "storage_prefix",
        "summary", "files", "equipment", "deduplication", "raw_extracted", "equipment_list",
    }
    assert document["project_id"] is None
    assert document["summary"]["total_files"] == 1
    assert document["summary"]["success_count"] == 1
    assert document["equipment"][0]["equipment_list_fields"]["CONNECTION STYLE / 形式"] is None
    assert document["equipment"][0]["equipment_list_field_sources"]["CONNECTION STYLE / 形式"] is None
    raw = json.loads(output.read_text(encoding="utf-8"))["raw_extracted"]
    assert raw[0]["equipment_count"] == 1
    assert raw[0]["equipment"][0]["equipment_list_fields"]
    assert "data" not in raw[0]


def test_single_excel_document_uses_same_envelope(tmp_path):
    session = server.Session(tmp_path / "filter.xls", "filter.xls")
    session.data = _extracted("filter.xls")

    document = server._single_excel_json_document(session)

    assert set(document) == {
        "project_id", "file_id", "created_at", "storage_backend", "storage_prefix",
        "summary", "files", "equipment", "deduplication", "raw_extracted", "equipment_list",
    }
    assert document["project_id"] is None
    assert document["file_id"] == session.id
    assert document["equipment"][0]["equipment_list_fields"]["MODEL NO. / 型号"] is None
    assert document["equipment"][0]["equipment_list_fields"]["MODEL COND. / 模型状态"] is None
    assert document["equipment"][0]["equipment_list_fields"]["BLOCK NAME / 图块名"] is None
    assert document["equipment"][0]["equipment_list_fields"]["Handle"] is None
    assert document["raw_extracted"][0]["equipment"][0]["PID号"] == "PID-001"
    assert "文件信息" not in document
    assert "关联明细" not in document
