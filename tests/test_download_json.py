"""Regression coverage for the downloadable extracted JSON file."""
import asyncio
import json
from pathlib import Path

from src import server


def test_download_returns_indented_utf8_json_with_a_unicode_filename() -> None:
    session = server.Session(Path("example.xls"), "阀门参数表.xls")
    session.data = {"文件信息": {"名称": "调节阀"}, "按位号": {"PV-001": {"PID号": "P-001"}}}
    server.sessions[session.id] = session

    try:
        response = asyncio.run(server.download(session.id))
    finally:
        server.sessions.pop(session.id, None)

    assert response.media_type == "application/json"
    assert response.headers["content-disposition"].startswith("attachment; filename=extracted.json;")
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    saved = json.loads(response.body.decode("utf-8"))
    assert saved["project_id"] is None
    assert saved["file_id"] == session.id
    assert saved["summary"]["total_files"] == 1
    assert saved["summary"]["missing_pid_count"] == 1
    assert saved["raw_extracted"][0]["data"] == session.data
    assert saved["equipment"] == []
    assert '\n  "project_id": null' in response.body.decode("utf-8")
