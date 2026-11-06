"""Tests for batch JSON export from ZIP uploads."""

from __future__ import annotations

import io
import json
import zipfile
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
    monkeypatch.setattr(server, "BATCH_JSON_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "BATCH_JSON_UPLOAD_DIR", tmp_path / "uploads")
    server.BATCH_JSON_EXPORTS.clear()
    return TestClient(server.app)


def _zip_bytes(files: list[Path]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, path in enumerate(files, start=1):
            archive.write(path, f"folder_{index}/{path.name}")
    return buffer.getvalue()


def test_batch_json_export_zip_with_multiple_excel_files(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post(
        "/api/batch-json/export",
        files={"file": ("source.zip", _zip_bytes(SAMPLE_FILES), "application/zip")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "batch_json_export.zip"
    assert payload["download_url"] == f"/api/batch-json/download/{payload['file_id']}"
    assert payload["report"]["summary"]["total_files"] == len(SAMPLE_FILES)
    assert payload["report"]["summary"]["success_count"] == len(SAMPLE_FILES)
    assert payload["report"]["summary"]["failed_count"] == 0

    output = tmp_path / "outputs" / f"batch_json_export_{payload['file_id']}.zip"
    assert output.exists()

    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        assert "batch_report.json" not in names
        assert len(names) == len(SAMPLE_FILES)
        json_names = [name for name in names if name.endswith("_extracted.json")]
        assert len(json_names) == len(SAMPLE_FILES)
        first_json = json.loads(archive.read(json_names[0]).decode("utf-8"))
        assert first_json["project_id"] is None
        assert len(first_json["raw_extracted"]) == 1
        assert "equipment" in first_json

    download = client.get(payload["download_url"])
    assert download.status_code == 200
    assert download.content[:2] == b"PK"


def test_batch_json_export_rejects_non_zip(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post(
        "/api/batch-json/export",
        files={"file": ("notes.txt", b"not zip", "text/plain")},
    )

    assert response.status_code == 400
    assert "zip" in response.json()["detail"].casefold()


def test_batch_json_export_rejects_empty_zip(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w"):
        pass

    response = client.post(
        "/api/batch-json/export",
        files={"file": ("empty.zip", buffer.getvalue(), "application/zip")},
    )

    assert response.status_code == 400
    assert "Excel" in response.json()["detail"]


def test_batch_json_export_rejects_zip_slip(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil.xls", b"bad")

    response = client.post(
        "/api/batch-json/export",
        files={"file": ("bad.zip", buffer.getvalue(), "application/zip")},
    )

    assert response.status_code == 400
    assert "\u4e0d\u5b89\u5168\u8def\u5f84" in response.json()["detail"]
