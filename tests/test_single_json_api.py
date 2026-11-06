"""Tests for the no-LLM single Excel JSON export flow."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook

from src import server


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "BATCH_EQUIPMENT_JSON_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_JSON_EXPORTS.clear()
    return TestClient(server.app)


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


def test_single_json_export_uses_local_parser_and_downloads(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    calls: list[Path] = []

    def fake_extract(path: Path) -> dict:
        calls.append(path)
        return _extracted(path.name)

    monkeypatch.setattr(server, "extract_excel", fake_extract)
    source = tmp_path / "filter.xls"
    source.write_bytes(b"not parsed by the fake parser")

    with source.open("rb") as handle:
        response = client.post(
            "/api/single-json/export",
            files={"file": (source.name, handle, "application/vnd.ms-excel")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["source_filename"] == source.name
    assert payload["filename"] == f"equipment_json_{payload['file_id']}.json"
    assert payload["download_url"] == f"/api/equipment-json/download/{payload['file_id']}"
    assert payload["summary"]["equipment_count"] == 1
    assert "raw_extracted" not in payload
    assert calls and calls[0].name == source.name

    output = tmp_path / "outputs" / payload["filename"]
    assert output.exists()
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["summary"]["total_files"] == 1
    assert saved["summary"]["success_count"] == 1
    assert saved["equipment"][0]["PID号"] == "PID-001"

    download = client.get(payload["download_url"])
    assert download.status_code == 200
    assert json.loads(download.content.decode("utf-8"))["file_id"] == payload["file_id"]


def test_single_json_export_rejects_non_excel(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    source = tmp_path / "notes.txt"
    source.write_text("not excel", encoding="utf-8")

    with source.open("rb") as handle:
        response = client.post("/api/single-json/export", files={"file": (source.name, handle, "text/plain")})

    assert response.status_code == 400


def test_single_json_export_parses_real_xlsx_without_chat(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    source = tmp_path / "filter.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["ITEM NO. 设备位号", "P&ID NO. P&ID图号", "EQUIPMENT NAME 设备名称"])
    sheet.append(["FC-001", "PID-001", "Filter Cartridge"])
    book.save(source)

    with source.open("rb") as handle:
        response = client.post(
            "/api/single-json/export",
            files={"file": (source.name, handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )

    assert response.status_code == 200
    downloaded = client.get(response.json()["download_url"])
    assert downloaded.status_code == 200
    document = downloaded.json()
    assert document["summary"]["total_files"] == 1
    assert document["equipment"][0]["位号"] == "FC-001"
    assert document["equipment"][0]["PID号"] == "PID-001"
