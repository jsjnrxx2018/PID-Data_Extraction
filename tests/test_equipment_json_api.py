"""Tests for the equipment JSON export API."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src import server

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "test_data_cleared"
SAMPLE_FILES = [
    SOURCE_DIR / "PP24-0372-T-000262_Pressure Control Valve.xls",
    SOURCE_DIR / "PP24-0372-T-000259_Ball Valve List.xls",
]


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "BATCH_EQUIPMENT_JSON_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_JSON_EXPORTS.clear()
    return TestClient(server.app)


def test_equipment_json_export_and_download(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    opened = [path.open("rb") for path in SAMPLE_FILES]
    try:
        files = [("files", (path.name, handle, "application/vnd.ms-excel")) for path, handle in zip(SAMPLE_FILES, opened)]
        response = client.post("/api/equipment-json/export", files=files)
    finally:
        for handle in opened:
            handle.close()

    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == f"equipment_json_{payload['file_id']}.json"
    assert payload["download_url"] == f"/api/equipment-json/download/{payload['file_id']}"
    assert payload["uploaded_files"] == len(SAMPLE_FILES)
    assert payload["success_files"] == len(SAMPLE_FILES)
    assert payload["failed_files"] == 0
    assert payload["report"]["summary"]["total_files"] == len(SAMPLE_FILES)
    assert payload["report"]["summary"]["success_count"] == len(SAMPLE_FILES)

    output = tmp_path / "outputs" / f"equipment_json_{payload['file_id']}.json"
    assert output.exists()

    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["summary"]["success_count"] == len(SAMPLE_FILES)
    assert len(saved["files"]) == len(SAMPLE_FILES)
    assert all(item["status"] == "success" for item in saved["files"])
    assert saved["project_id"] is None
    assert len(saved["raw_extracted"]) == len(SAMPLE_FILES)
    assert all("equipment" in item for item in saved["raw_extracted"])
    assert all("data" not in item for item in saved["raw_extracted"])
    assert "deduplication" in saved
    assert all("data" not in item for item in payload["report"]["files"])
    assert all("文件信息" not in item for item in payload["report"]["files"])

    download = client.get(payload["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/json")
    downloaded = json.loads(download.content.decode("utf-8"))
    assert downloaded["summary"]["success_count"] == len(SAMPLE_FILES)
    assert downloaded["project_id"] is None


def test_equipment_json_export_rejects_missing_files(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post("/api/equipment-json/export")

    assert response.status_code == 400


def test_equipment_json_export_rejects_non_excel(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    source = tmp_path / "notes.txt"
    source.write_text("not excel", encoding="utf-8")

    with source.open("rb") as handle:
        response = client.post("/api/equipment-json/export", files=[("files", (source.name, handle, "text/plain"))])

    assert response.status_code == 400
    assert "不支持" in response.json()["detail"]


def test_equipment_json_download_missing_file_returns_404(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.get("/api/equipment-json/download/aaaaaaaaaaaa")

    assert response.status_code == 404
