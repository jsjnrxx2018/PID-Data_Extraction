"""Tests for project-isolated equipment JSON APIs."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from src import server


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setattr(server, "PROJECT_STORAGE_ROOT", tmp_path / "project_data")
    monkeypatch.setattr(server, "PROJECT_UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(server.cfg, "storage_backend", "local")

    def fake_equipment_list(project_id: str, file_id: str, extractions):
        if not extractions:
            return None
        return server._store_project_bytes(
            project_id,
            server._project_equipment_list_parts(file_id),
            b"xlsx-test-data",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    monkeypatch.setattr(server, "_generate_project_equipment_list", fake_equipment_list)
    return TestClient(server.app)


class _FakeObject:
    def __init__(self, object_name: str):
        self.object_name = object_name


class _FakeMinioClient:
    def __init__(self, objects: list[str], storage: dict[str, bytes]):
        self._objects = objects
        self._storage = storage

    def list_objects(self, bucket: str, prefix: str = "", recursive: bool = False):
        for name in self._objects:
            if name.startswith(prefix):
                yield _FakeObject(name)

    def get_object(self, bucket: str, object_name: str):
        from io import BytesIO

        class _Response(BytesIO):
            def close(self):
                pass

            def release_conn(self):
                pass

        return _Response(self._storage[object_name])

    def put_object(self, bucket: str, object_name: str, data, length: int, content_type: str = "application/octet-stream"):
        self._storage[object_name] = data.read(length)
        if object_name not in self._objects:
            self._objects.append(object_name)

    def fput_object(self, bucket: str, object_name: str, file_path: str, content_type: str = "application/octet-stream"):
        self._storage[object_name] = Path(file_path).read_bytes()
        if object_name not in self._objects:
            self._objects.append(object_name)
        return {"bucket": bucket, "object": object_name}

    def bucket_exists(self, bucket: str) -> bool:
        return True


def _fake_extraction(path: Path) -> dict:
    pid = None if "missing" in path.name else "PP24-0372-T-000262"
    return {
        "文件信息": {
            "文件名": path.name,
            "位号记录数": 1,
            "坐标提取记录数": 0,
        },
        "公共参数": {},
        "按位号": {},
        "关联明细": [
            {
                "序号": 1,
                "位号": "PCV-101",
                "PID号": pid,
                "字段": {"EQUIPMENT NAME 设备名称": "Pressure Control Valve"},
            }
        ],
        "未找到": [],
        "source_file": path.name,
        "record_count": 0,
        "records": [],
    }


def test_project_json_export_download_and_latest(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "extract_excel", _fake_extraction)

    response = client.post(
        "/api/projects/test_data_cleared/json/export",
        files=[
            ("files", ("valve_a.xls", b"excel-a", "application/vnd.ms-excel")),
            ("files", ("valve_b.xlsx", b"excel-b", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["project_id"] == "test_data_cleared"
    assert server._is_equipment_file_id(payload["file_id"])
    assert re.fullmatch(r"\d{8}_\d{6}_[0-9a-f]{8}", payload["file_id"])
    assert payload["filename"] == f"equipment_json_{payload['file_id']}.json"
    assert payload["download_url"] == f"/api/projects/test_data_cleared/json/download/{payload['file_id']}"
    assert payload["latest_url"] == "/api/projects/test_data_cleared/equipment/latest"
    assert payload["equipment_list_filename"] == f"Equipment_List_filled_{payload['file_id']}.xlsx"
    assert payload["equipment_list_download_url"] == f"/api/projects/test_data_cleared/equipment-list/download/{payload['file_id']}"
    assert payload["uploaded_files"] == 2
    assert payload["success_files"] == 2
    assert payload["failed_files"] == 0
    assert payload["equipment_count"] == 2

    project_root = tmp_path / "project_data" / "test_data_cleared"
    output = project_root / "json" / f"equipment_json_{payload['file_id']}.json"
    latest = project_root / "json" / "latest_equipment.json"
    assert output.exists()
    assert latest.exists()
    assert (project_root / "raw" / payload["file_id"] / "valve_a.xls").exists()
    assert (project_root / "cleaned" / payload["file_id"] / "valve_a.xls").exists()
    assert (project_root / "outputs" / payload["equipment_list_filename"]).exists()
    assert not list((project_root / "outputs").glob("*.json"))

    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["project_id"] == "test_data_cleared"
    assert saved["summary"]["total_files"] == 2
    assert saved["summary"]["success_count"] == 2
    assert saved["summary"]["equipment_count"] == 2
    assert len(saved["files"]) == 2
    assert len(saved["raw_extracted"]) == 2
    assert saved["equipment"][0]["PID号"] == "PP24-0372-T-000262"
    assert saved["equipment"][0]["equipment_list_fields"]["ITEM NO. / 设备位号"] == "PCV-101"
    assert saved["equipment"][0]["equipment_list_fields"]["P&ID NO. / P&ID图号"] == "PP24-0372-T-000262"
    assert saved["equipment"][0]["equipment_list_field_sources"]["ITEM NO. / 设备位号"] == "detail.位号"

    download = client.get(payload["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/json")
    assert json.loads(download.content.decode("utf-8"))["file_id"] == payload["file_id"]

    latest_response = client.get(payload["latest_url"])
    assert latest_response.status_code == 200
    assert latest_response.json()["file_id"] == payload["file_id"]

    equipment_download = client.get(payload["equipment_list_download_url"])
    assert equipment_download.status_code == 200
    assert equipment_download.content == b"xlsx-test-data"
    assert equipment_download.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def test_new_file_id_contains_local_time_and_unique_suffix() -> None:
    first = server._new_file_id()
    second = server._new_file_id()

    assert re.fullmatch(r"\d{8}_\d{6}_[0-9a-f]{8}", first)
    assert re.fullmatch(r"\d{8}_\d{6}_[0-9a-f]{8}", second)
    assert first != second
    assert server._is_equipment_file_id(first)


def test_project_json_export_records_missing_pid_without_cleaning(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "extract_excel", _fake_extraction)

    response = client.post(
        "/api/projects/工艺/json/export",
        files=[("files", ("missing_pid.xls", b"excel", "application/vnd.ms-excel"))],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["success_files"] == 0
    assert payload["missing_pid_files"] == 1
    assert payload["equipment_count"] == 0
    assert payload["equipment_list_filename"] is None
    assert payload["equipment_list_download_url"] is None

    project_root = tmp_path / "project_data" / "工艺"
    output = project_root / "json" / f"equipment_json_{payload['file_id']}.json"
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["files"][0]["status"] == "missing_pid"
    assert saved["files"][0]["reason"] == "未解析到 PID号"
    assert "json_ref" not in saved["files"][0]
    assert not (project_root / "json" / payload["file_id"] / "missing_pid_extracted.json").exists()
    assert not (project_root / "cleaned" / payload["file_id"] / "missing_pid.xls").exists()
    assert not (project_root / "outputs").exists()


def test_project_json_export_rejects_missing_files(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post("/api/projects/test_data_cleared/json/export")

    assert response.status_code == 400


def test_project_json_export_rejects_non_excel(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post(
        "/api/projects/test_data_cleared/json/export",
        files=[("files", ("notes.txt", b"not excel", "text/plain"))],
    )

    assert response.status_code == 400
    assert "不支持" in response.json()["detail"]


def test_project_json_export_rejects_unsafe_project_id(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.post(
        "/api/projects/../json/export",
        files=[("files", ("valve.xls", b"excel", "application/vnd.ms-excel"))],
    )

    assert response.status_code in {400, 404}


def test_project_json_download_missing_file_returns_404(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)

    response = client.get("/api/projects/test_data_cleared/json/download/aaaaaaaaaaaa")

    assert response.status_code == 404


def test_project_json_export_from_storage_scans_minio_prefix(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "extract_excel", _fake_extraction)
    monkeypatch.setattr(server, "_uses_minio_storage", lambda: True)
    monkeypatch.setattr(server, "_project_storage_backend", lambda: "minio")

    storage = {
        "test_data_cleared/projectA/valve_a.xls": b"excel-a",
        "test_data_cleared/projectA/sub/valve_b.xlsx": b"excel-b",
        "test_data_cleared/projectA/outputs/ignore.xls": b"ignore",
        "test_data_cleared/projectA/json/old.json": b"{}",
        "test_data_cleared/projectA/List/summary.xls": b"ignore-summary",
        "test_data_cleared/projectA/list/summary-lowercase.xlsx": b"ignore-summary",
        "other_project/file.xls": b"bad",
    }
    objects = list(storage.keys())
    monkeypatch.setattr(server, "_minio_client", lambda: _FakeMinioClient(objects, storage))

    response = client.post(
        "/api/projects/test_data_cleared/json/export-from-storage",
        params={"source_prefix": "projectA"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["project_id"] == "test_data_cleared"
    assert payload["source_prefix"] == "projectA"
    assert payload["source_files"] == 2
    assert payload["uploaded_files"] == 2
    assert payload["success_files"] == 2
    assert payload["missing_pid_files"] == 0
    assert payload["equipment_count"] == 2
    assert payload["equipment_list_filename"] == f"Equipment_List_filled_{payload['file_id']}.xlsx"
    assert payload["equipment_list_download_url"] == f"/api/projects/test_data_cleared/equipment-list/download/{payload['file_id']}"
    assert f"test_data_cleared/outputs/{payload['equipment_list_filename']}" in storage
    assert not any(name.startswith("test_data_cleared/outputs/") and name.endswith(".json") for name in storage)


def test_project_source_scanner_ignores_list_directories() -> None:
    assert server._is_project_source_excel("Data Sheet/device.xls")
    assert not server._is_project_source_excel("List/device.xls")
    assert not server._is_project_source_excel("list/subfolder/device.xlsx")
    assert not server._is_project_source_excel("LIST/device.xlsm")


def test_storage_dedup_happens_before_parse_and_preserves_distinct_same_names(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from io import BytesIO

    real_generate = server._generate_project_equipment_list
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(server, '_generate_project_equipment_list', real_generate)
    monkeypatch.setattr(server.cfg, 'storage_backend', 'minio')
    storage = {
        'dedup/00 收集的Excel/valve.xls': b'excel-a',
        'dedup/02 Filter-Cobetter/valve.xls': b'excel-a',
        'dedup/03 Other/renamed.xls': b'excel-a',
        'dedup/04 Other/valve.xls': b'excel-b',
    }
    original = storage.copy()
    monkeypatch.setattr(server, '_minio_client', lambda: _FakeMinioClient(list(storage), storage))
    parsed = []

    def extract(path):
        parsed.append(path.read_bytes())
        return _fake_extraction(path)

    monkeypatch.setattr(server, 'extract_excel', extract)
    r = client.post('/api/projects/dedup/json/export-from-storage')
    assert r.status_code == 200, r.text
    payload = r.json()
    summary = payload['report']['summary']
    assert summary['total_files'] == 4
    assert summary['unique_files'] == summary['parsed_count'] == summary['success_count'] == 2
    assert summary['duplicate_count'] == 2
    assert summary['equipment_count'] == 2
    assert parsed == [b'excel-a', b'excel-b']
    duplicates = [f for f in payload['report']['files'] if f['status'] == 'duplicate']
    assert all(f['duplicate_of'] == '02 Filter-Cobetter/valve.xls' for f in duplicates)
    saved = client.get(payload['download_url']).json()
    assert len(saved['raw_extracted']) == len(saved['equipment']) == 2
    assert len(saved['deduplication']['duplicates']) == 2
    batch = payload['file_id']
    assert len([k for k in storage if k.startswith(f'dedup/cleaned/{batch}/')]) == 2
    assert f'dedup/json/{batch}/02 Filter-Cobetter/valve_extracted.json' in storage
    assert f'dedup/json/{batch}/04 Other/valve_extracted.json' in storage
    download = client.get(payload['equipment_list_download_url'])
    assert download.status_code == 200
    assert load_workbook(BytesIO(download.content)).active.max_row == 5
    assert all(storage[k] == v for k,v in original.items())


def test_upload_dedup_and_same_name_different_content_do_not_overwrite(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    parsed = []

    def extract(path):
        parsed.append(path.read_bytes())
        return _fake_extraction(path)

    monkeypatch.setattr(server, 'extract_excel', extract)
    response = client.post('/api/projects/dedup/json/export', files=[
        ('files', ('a.xls', b'aaa', 'application/vnd.ms-excel')),
        ('files', ('a.xls', b'aaa', 'application/vnd.ms-excel')),
        ('files', ('a.xls', b'bbb', 'application/vnd.ms-excel')),
    ])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert sorted(parsed) == [b'aaa', b'bbb']
    assert payload['report']['summary']['duplicate_count'] == 1
    batch = tmp_path / 'project_data' / 'dedup'
    assert (batch / 'raw' / payload['file_id'] / 'a.xls').read_bytes() == b'aaa'
    assert (batch / 'raw' / payload['file_id'] / '__uploads__' / '0003' / 'a.xls').read_bytes() == b'bbb'
    assert len(list((batch / 'json' / payload['file_id']).rglob('*_extracted.json'))) == 2


def test_project_dedup_status_accounting_and_parse_failure(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    sources = []
    for name, body in [('bad.xls', b'bad'), ('copy.xls', b'bad'), ('missing.xls', b'missing'), ('good.xls', b'good')]:
        path = tmp_path / name
        path.write_bytes(body)
        sources.append({'source_file': name, 'path': path})
    sources.append({'source_file': 'gone.xls', 'path': tmp_path / 'gone.xls'})
    calls = []

    def extract(path):
        calls.append(path.name)
        if path.read_bytes() == b'bad':
            raise ValueError('invalid workbook')
        return _fake_extraction(path)

    monkeypatch.setattr(server, 'extract_excel', extract)
    doc = server._create_project_json_export('dedup', 'abc123', sources)
    s = doc['summary']
    assert s['total_files'] == 5
    assert s['duplicate_count'] == 1
    assert s['failed_count'] == 2
    assert s['missing_pid_count'] == s['success_count'] == 1
    assert s['total_files'] == s['duplicate_count'] + s['failed_count'] + s['missing_pid_count'] + s['success_count']
    assert 'copy.xls' not in calls and 'gone.xls' not in calls
