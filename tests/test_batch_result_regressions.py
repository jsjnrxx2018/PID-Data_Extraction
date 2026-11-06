"""ZIP result contracts and artifacts, using real workbooks and isolated storage."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from src import server


FILE_ID = "b" * 12
MODES = ("archive", "summary")


@pytest.fixture
def batch_client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "BATCH_JSON_UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(server, "BATCH_JSON_OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(server, "BATCH_JSON_EXPORTS", {})
    monkeypatch.setattr(server, "BATCH_SUMMARY_JSON_EXPORTS", {})
    monkeypatch.setattr(server, "_new_file_id", lambda: FILE_ID)
    with TestClient(server.app) as client:
        yield client


def workbook_bytes(tag="PV-001", pid="PID-001"):
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["Tag No.", "PID No.", "EQUIPMENT NAME 设备名称"])
    sheet.append([tag, pid, "Control Valve"])
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def post_batch(client, mode, members):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    endpoint = "/api/batch-json/export" + ("-summary" if mode == "summary" else "")
    return client.post(endpoint, files={"file": ("test.zip", stream.getvalue(), "application/zip")})


def download_path(mode):
    prefix = "/api/batch-json/summary/download" if mode == "summary" else "/api/batch-json/download"
    return f"{prefix}/{FILE_ID}"


@pytest.mark.parametrize("mode", MODES)
def test_all_failed_returns_details_without_download_artifact(batch_client, mode):
    response = post_batch(batch_client, mode, {
        "bad.xlsx": b"not an Excel file",
        "nested/also_bad.xlsx": b"also not an Excel file",
    })

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["message"] == "全部文件解析失败，未生成可下载结果"
    assert "download_url" not in detail
    report = detail["report"]
    assert report["summary"]["total_files"] == 2
    assert report["summary"]["success_count"] == 0
    assert report["summary"]["failed_count"] == 2
    assert {item["source_file"] for item in report["failures"]} == {"bad.xlsx", "nested/also_bad.xlsx"}
    assert all(item["error"] for item in report["failures"])
    assert not list(server.BATCH_JSON_OUTPUT_DIR.glob("*"))
    assert not server.BATCH_JSON_EXPORTS
    assert not server.BATCH_SUMMARY_JSON_EXPORTS
    assert batch_client.get(download_path(mode)).status_code == 404


@pytest.mark.parametrize("mode", MODES)
def test_partial_failure_reports_filename_and_preserves_successful_download(batch_client, mode):
    response = post_batch(batch_client, mode, {
        "good.xlsx": workbook_bytes(),
        "nested/bad.xlsx": b"not an Excel file",
    })

    assert response.status_code == 200
    payload = response.json()
    report = payload["report"]
    assert report["summary"]["total_files"] == 2
    assert report["summary"]["success_count"] == 1
    assert report["summary"]["failed_count"] == 1
    assert len(report["failures"]) == 1
    assert report["failures"][0]["source_file"] == "nested/bad.xlsx"
    assert report["failures"][0]["error"]
    download = batch_client.get(payload["download_url"])
    assert download.status_code == 200
    if mode == "archive":
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert archive.namelist() == ["good_extracted.json"]
            document = json.loads(archive.read("good_extracted.json"))
    else:
        document = download.json()
        assert report["files"] == document["files"]
        failed = next(item for item in report["files"] if item["status"] == "failed")
        assert report["failures"][0] == {"source_file": failed["source_file"], "error": failed["error"]}
    assert len(document["equipment"]) == 1
    assert document["equipment"][0]["位号"] == "PV-001"


@pytest.mark.parametrize("mode", MODES)
def test_successful_batch_keeps_each_equipment_record(batch_client, mode):
    response = post_batch(batch_client, mode, {
        "good.xlsx": workbook_bytes("PV-001"),
        "nested/second.xlsx": workbook_bytes("PV-002"),
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["report"]["summary"]["success_count"] == 2
    assert payload["report"]["summary"]["failed_count"] == 0
    assert payload["report"]["failures"] == []
    download = batch_client.get(payload["download_url"])
    assert download.status_code == 200
    if mode == "archive":
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert set(archive.namelist()) == {"good_extracted.json", "nested/second_extracted.json"}
            documents = [json.loads(archive.read(name)) for name in archive.namelist()]
            tags = {row["位号"] for document in documents for row in document["equipment"]}
    else:
        tags = {row["位号"] for row in download.json()["equipment"]}
    assert tags == {"PV-001", "PV-002"}


def test_summary_missing_pid_is_not_misreported_as_all_parse_failures(batch_client):
    response = post_batch(batch_client, "summary", {
        "missing_pid.xlsx": workbook_bytes(pid=None),
        "bad.xlsx": b"not an Excel file",
    })

    assert response.status_code == 200
    payload = response.json()
    summary = payload["report"]["summary"]
    assert summary["parsed_count"] == 1
    assert summary["success_count"] == 0
    assert summary["missing_pid_count"] == 1
    assert summary["failed_count"] == 1
    assert payload["report"]["failures"][0]["source_file"] == "bad.xlsx"
    assert batch_client.get(payload["download_url"]).status_code == 200
