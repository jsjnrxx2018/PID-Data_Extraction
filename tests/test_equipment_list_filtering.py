"""Acceptance rules for Equipment List rows and source files."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

from src.equipment_list_writer import (
    DEFAULT_MAPPING,
    DEFAULT_TEMPLATE,
    _write_equipment_list_from_details,
    collect_extracted_details_from_paths,
)


def test_only_rows_with_real_tag_and_pid_are_written_and_numbered(tmp_path: Path) -> None:
    source = tmp_path / "source.xlsx"
    extracted = {"source_file": source.name, "公共参数": {}}
    rows = [
        {"位号": "TAG-001", "PID号": "PID-001", "字段": {}},
        {"位号": "", "PID号": "PID-002", "字段": {}},
        {"位号": "TAG-003", "PID号": "N/A", "字段": {}},
        {"位号": "TAG-004", "PID号": "-", "字段": {}},
        {"位号": "TAG-005", "PID号": "PID-005", "字段": {}},
    ]
    output = tmp_path / "result.xlsx"

    result = _write_equipment_list_from_details(
        [(source, extracted, row) for row in rows],
        DEFAULT_TEMPLATE,
        output,
        DEFAULT_MAPPING,
        processed_paths=[source],
    )

    sheet = load_workbook(output).active
    assert result.written_rows == 2
    assert sheet.max_row == 5
    assert [sheet.cell(row=row, column=1).value for row in (4, 5)] == ["1", "2"]
    assert [sheet.cell(row=row, column=2).value for row in (4, 5)] == ["TAG-001", "TAG-005"]
    assert [sheet.cell(row=row, column=9).value for row in (4, 5)] == ["PID-001", "PID-005"]

    report = json.loads(result.report_path.read_text(encoding="utf-8"))
    assert report["summary"]["written_rows"] == 2
    assert len(report["rows"]) == 2
    assert report["files_without_tag_or_pid"] == [source.name]


def test_deleted_filename_is_excluded_before_extraction(tmp_path: Path, monkeypatch) -> None:
    deleted = tmp_path / "PP26-0086-T-000041_Angle Valve--删除.xls"
    normal = tmp_path / "PP26-0086-T-000042_Angle Valve.xls"
    called: list[Path] = []

    def fake_extract(path: Path):
        called.append(path)
        return [(path, {"source_file": path.name}, {"位号": "TAG-042", "PID号": "PID-042", "字段": {}})], None

    monkeypatch.setattr("src.equipment_list_writer.extract_details_for_path", fake_extract)
    processed, details, failed, excluded = collect_extracted_details_from_paths([deleted, normal])

    assert processed == [normal]
    assert [path for path in called] == [normal]
    assert len(details) == 1
    assert not failed
    assert excluded == [{
        "source_file": deleted.name,
        "path": str(deleted),
        "reason": "文件名标记为删除",
    }]
