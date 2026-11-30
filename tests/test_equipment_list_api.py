"""Tests for the Equipment List web export API."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from src import server
from src.equipment_list_writer import has_valid_equipment_identifier, iter_extracted_details_from_paths

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "test_data_cleared"
SAMPLE_FILES = [
    SOURCE_DIR / "PP24-0372-T-000262_Pressure Control Valve.xls",
    SOURCE_DIR / "PP24-0372-T-000259_Ball Valve List.xls",
]
DETAIL_ROWS = "\u5173\u8054\u660e\u7ec6"
TAG_NO = "\u4f4d\u53f7"
PID_NO = "PID\u53f7"


def expected_details(paths: list[Path]) -> list[dict]:
    return [
        detail
        for _, _, detail in iter_extracted_details_from_paths(paths)
        if has_valid_equipment_identifier(detail.get(TAG_NO))
        and has_valid_equipment_identifier(detail.get(PID_NO))
    ]


def test_equipment_list_export_and_download_api(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    client = TestClient(server.app)

    opened = [path.open("rb") for path in SAMPLE_FILES]
    try:
        files = [("files", (path.name, handle, "application/vnd.ms-excel")) for path, handle in zip(SAMPLE_FILES, opened)]
        response = client.post("/api/equipment-list/export", files=files)
    finally:
        for handle in opened:
            handle.close()

    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "Equipment_List_filled.xlsx"
    assert payload["download_url"] == f"/api/equipment-list/download/{payload['file_id']}"
    assert payload["json_filename"] == f"equipment_json_{payload['file_id']}.json"
    assert payload["json_download_url"] == f"/api/equipment-json/download/{payload['file_id']}"
    assert payload["report"]["summary"]["processed_files"] == len(SAMPLE_FILES)
    assert payload["report"]["summary"]["written_rows"] == payload["written_rows"]
    assert "column_fill_rates" in payload["report"]

    output = tmp_path / f"Equipment_List_filled_{payload['file_id']}.xlsx"
    json_output = tmp_path / f"equipment_json_{payload['file_id']}.json"
    report_path = output.with_suffix(".report.json")
    assert output.exists()
    assert json_output.exists()
    assert report_path.exists()

    details = expected_details(SAMPLE_FILES)
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.max_row == 3 + payload["written_rows"]
    assert payload["written_rows"] == len(details)
    assert any(sheet.cell(row=row, column=19).value for row in range(4, sheet.max_row + 1))
    assert any(sheet.cell(row=row, column=20).value for row in range(4, sheet.max_row + 1))

    download = client.get(payload["download_url"])
    assert download.status_code == 200
    assert download.content[:2] == b"PK"

    json_download = client.get(payload["json_download_url"])
    assert json_download.status_code == 200
    json_document = json_download.json()
    assert json_document["file_id"] == payload["file_id"]
    assert json_document["summary"]["total_files"] == len(SAMPLE_FILES)
    assert len(json_document["raw_extracted"]) == len(SAMPLE_FILES)


def test_equipment_list_export_creates_downloadable_summary_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "EQUIPMENT_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    monkeypatch.setattr(
        server,
        "extract_excel",
        lambda path: {
            "source_file": path.name,
            "公共参数": {},
            "关联明细": [{"序号": 1, "位号": "XV-001", "PID号": "PID-001", "字段": {}}],
        },
    )

    def write_xlsx(paths, _template, output_path, _mapping, *, extract_workbook):
        assert extract_workbook(paths[0])["source_file"] == paths[0].name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"PK-test-xlsx")
        return SimpleNamespace(
            source_files=len(paths),
            written_rows=1,
            report={
                "summary": {"processed_files": len(paths), "written_rows": 1},
                "files_without_tag_or_pid": [],
                "failed_files": [],
                "excluded_files": [],
                "column_fill_rates": {},
            },
        )

    monkeypatch.setattr(
        "src.equipment_list_writer.write_equipment_list_from_files",
        write_xlsx,
    )
    client = TestClient(server.app)

    response = client.post(
        "/api/equipment-list/export",
        files={"files": ("mock.xls", b"excel", "application/vnd.ms-excel")},
    )

    assert response.status_code == 200
    payload = response.json()
    xlsx_response = client.get(payload["download_url"])
    json_response = client.get(payload["json_download_url"])
    assert xlsx_response.status_code == 200
    assert json_response.status_code == 200
    document = json.loads(json_response.content.decode("utf-8"))
    assert document["file_id"] == payload["file_id"]
    assert document["summary"]["total_files"] == 1
    assert document["equipment"][0]["位号"] == "XV-001"


def test_equipment_list_export_rejects_missing_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    client = TestClient(server.app)

    response = client.post("/api/equipment-list/export")

    assert response.status_code == 400


def test_equipment_list_export_rejects_non_excel(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    client = TestClient(server.app)

    source = tmp_path / "notes.txt"
    source.write_text("not excel", encoding="utf-8")

    with source.open("rb") as handle:
        response = client.post("/api/equipment-list/export", files=[("files", (source.name, handle, "text/plain"))])

    assert response.status_code == 400
    assert "不支持" in response.json()["detail"]


def test_equipment_list_download_missing_file_returns_404(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path)
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    client = TestClient(server.app)

    response = client.get("/api/equipment-list/download/aaaaaaaaaaaa")

    assert response.status_code == 404


def test_equipment_list_export_rejects_files_without_detail_rows(tmp_path: Path, monkeypatch) -> None:
    from openpyxl import Workbook

    monkeypatch.setattr(server, "EQUIPMENT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_JSON_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(server, "EQUIPMENT_UPLOAD_DIR", tmp_path / "uploads")
    server.EQUIPMENT_EXPORTS.clear()
    server.EQUIPMENT_JSON_EXPORTS.clear()
    client = TestClient(server.app)

    source = tmp_path / "empty.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet["A1"] = "not equipment data"
    workbook.save(source)

    with source.open("rb") as handle:
        response = client.post("/api/equipment-list/export", files=[("files", (source.name, handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))])

    assert response.status_code == 400
    assert "Equipment List" in response.json()["detail"]
    assert not list(tmp_path.glob("Equipment_List_filled_*.xlsx"))
