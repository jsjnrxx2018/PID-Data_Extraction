"""A waiting project download must not prevent independent requests from running."""

import asyncio
import json
from threading import Event

import httpx
import pytest

from src import server


FILE_ID = "b" * 12
JSON_BODY = b'{"equipment":[{"tag":"PV-001"}]}'
XLSX_BODY = b"project-equipment-list-bytes"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class StorageGate:
    """Hold storage until the test releases it; a timeout only prevents hangs."""

    def __init__(self):
        self.started = Event()
        self.release = Event()
        self.timed_out = Event()

    def wait(self):
        self.started.set()
        if not self.release.wait(timeout=3):
            self.timed_out.set()


async def download_with_concurrent_health(path, gate):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app), base_url="http://audit"
    ) as client:
        download = asyncio.create_task(client.get(path))
        try:
            assert await asyncio.to_thread(gate.started.wait, 3), "Storage was not called"
            assert not gate.timed_out.is_set(), "Storage blocked the event loop until its safety timeout"
            assert not download.done(), "The download completed before the blocked-storage check"

            health = await asyncio.wait_for(client.get("/api/health"), timeout=3)
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}
            # The independent request must finish while storage is still waiting,
            # rather than merely returning once the slow download has completed.
            assert not gate.release.is_set()
            assert not gate.timed_out.is_set(), "Health could only run after storage stopped waiting"
            assert not download.done(), "Health was delayed until the download completed"
        finally:
            gate.release.set()
            response = await asyncio.wait_for(download, timeout=3)
    return response


@pytest.mark.parametrize(
    "endpoint,parts,body,media_type,disposition",
    [
        (
            f"equipment-list/download/{FILE_ID}",
            ("outputs", f"Equipment_List_filled_{FILE_ID}.xlsx"),
            XLSX_BODY,
            XLSX_TYPE,
            f'attachment; filename="Equipment_List_filled_{FILE_ID}.xlsx"',
        ),
        (
            "equipment-list/latest",
            ("outputs", f"Equipment_List_filled_{FILE_ID}.xlsx"),
            XLSX_BODY,
            XLSX_TYPE,
            f'attachment; filename="Equipment_List_filled_{FILE_ID}.xlsx"',
        ),
        (
            f"json/download/{FILE_ID}",
            ("json", f"equipment_json_{FILE_ID}.json"),
            JSON_BODY,
            "application/json",
            f"attachment; filename*=UTF-8''equipment_json_{FILE_ID}.json",
        ),
        (
            "equipment/latest",
            ("json", "latest_equipment.json"),
            JSON_BODY,
            "application/json",
            None,
        ),
    ],
)
def test_project_download_allows_health_while_storage_is_waiting(
    monkeypatch, endpoint, parts, body, media_type, disposition
):
    gate = StorageGate()
    reads = []

    def read_project_bytes(project_id, requested_parts):
        reads.append((project_id, requested_parts))
        gate.wait()
        return body

    monkeypatch.setattr(server, "_read_project_bytes", read_project_bytes)
    monkeypatch.setattr(server, "_latest_project_equipment_list_file_id", lambda project_id: FILE_ID)

    response = asyncio.run(download_with_concurrent_health(f"/api/projects/audit/{endpoint}", gate))

    assert response.status_code == 200
    assert reads == [("audit", parts)]
    assert response.headers["content-type"] == media_type
    if disposition is not None:
        assert response.headers["content-disposition"] == disposition
        assert response.content == body
    else:
        assert response.json() == json.loads(JSON_BODY)
        assert response.headers["cache-control"] == "no-cache"


def test_latest_equipment_lookup_allows_health_while_storage_is_waiting(monkeypatch):
    gate = StorageGate()
    lookups = []
    reads = []

    def latest_file_id(project_id):
        lookups.append(project_id)
        gate.wait()
        return FILE_ID

    def read_project_bytes(project_id, parts):
        reads.append((project_id, parts))
        return XLSX_BODY

    monkeypatch.setattr(server, "_latest_project_equipment_list_file_id", latest_file_id)
    monkeypatch.setattr(server, "_read_project_bytes", read_project_bytes)

    response = asyncio.run(
        download_with_concurrent_health("/api/projects/audit/equipment-list/latest", gate)
    )

    assert response.status_code == 200
    assert response.content == XLSX_BODY
    assert response.headers["content-type"] == XLSX_TYPE
    assert response.headers["content-disposition"] == (
        f'attachment; filename="Equipment_List_filled_{FILE_ID}.xlsx"'
    )
    assert lookups == ["audit"]
    assert reads == [("audit", ("outputs", f"Equipment_List_filled_{FILE_ID}.xlsx"))]
