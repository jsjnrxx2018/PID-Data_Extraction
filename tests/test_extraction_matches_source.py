"""Verify extracted JSON against the source Excel workbooks.

These tests intentionally read the source workbook independently from the
production parser. That makes the checks useful as regression coverage: if the
application misses a Tag No./PID No. table, or if coordinate-based records no
longer point back to the source cells, the test fails with the affected file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from src import server


ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = ROOT / "test_data_cleared"
EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm"}
PID_PATTERN = re.compile(r"PP\d{2}-\d{4}-T-\d{6}", re.IGNORECASE)
TAG_PATTERN = re.compile(r"^[A-Z]{1,5}\d{0,3}-[A-Z]{1,8}\d{2,4}[A-Z]?$", re.IGNORECASE)
COORDINATE_PATTERN = re.compile(r"\$?([A-Za-z]+)\$?(\d+)")

FILE_INFO = "\u6587\u4ef6\u4fe1\u606f"
FILENAME = "\u6587\u4ef6\u540d"
TAG_RECORD_COUNT = "\u4f4d\u53f7\u8bb0\u5f55\u6570"
BY_TAG = "\u6309\u4f4d\u53f7"
DETAIL_ROWS = "\u5173\u8054\u660e\u7ec6"
TAG_NO = "\u4f4d\u53f7"
PID_NO = "PID\u53f7"
CHINESE_FILE = "\u6587\u4ef6"
PIPE_NUMBER = "\u7ba1\u7ebf\u53f7"


@dataclass(frozen=True)
class SourceCell:
    sheet: str
    row: int
    column: int
    value: Any


class SourceWorkbook:
    def __init__(self, path: Path):
        self.path = path
        self.cells: list[SourceCell] = []
        self._values: dict[tuple[str, int, int], Any] = {}
        if path.suffix.lower() == ".xls":
            self._read_xls(path)
        elif path.suffix.lower() in {".xlsx", ".xlsm"}:
            self._read_ooxml(path)
        else:
            raise ValueError(f"Unsupported workbook suffix: {path.suffix}")

    def value_at(self, sheet_name: str, coordinate: str) -> Any:
        row, column = parse_coordinate(coordinate)
        return self._values.get((sheet_name, row, column))

    def _read_xls(self, path: Path) -> None:
        import xlrd

        workbook = xlrd.open_workbook(str(path), formatting_info=True)
        for sheet in workbook.sheets():
            anchors: dict[tuple[int, int], tuple[int, int]] = {}
            for row_low, row_high, col_low, col_high in sheet.merged_cells:
                for row in range(row_low, row_high):
                    for column in range(col_low, col_high):
                        anchors[(row, column)] = (row_low, col_low)
            seen: set[tuple[int, int]] = set()
            for row in range(sheet.nrows):
                for column in range(sheet.ncols):
                    anchor = anchors.get((row, column), (row, column))
                    anchor_value = normalize_value(sheet.cell_value(*anchor))
                    self._values[(sheet.name, row, column)] = anchor_value
                    if anchor not in seen:
                        seen.add(anchor)
                        if anchor_value is not None:
                            self.cells.append(SourceCell(sheet.name, anchor[0], anchor[1], anchor_value))

    def _read_ooxml(self, path: Path) -> None:
        from openpyxl import load_workbook

        workbook = load_workbook(path, data_only=True, read_only=False)
        for sheet in workbook.worksheets:
            anchors: dict[tuple[int, int], tuple[int, int]] = {}
            for merged_range in sheet.merged_cells.ranges:
                min_column, min_row, max_column, max_row = merged_range.bounds
                for row in range(min_row, max_row + 1):
                    for column in range(min_column, max_column + 1):
                        anchors[(row - 1, column - 1)] = (min_row - 1, min_column - 1)
            seen: set[tuple[int, int]] = set()
            for row in range(sheet.max_row):
                for column in range(sheet.max_column):
                    anchor = anchors.get((row, column), (row, column))
                    anchor_value = normalize_value(sheet.cell(anchor[0] + 1, anchor[1] + 1).value)
                    self._values[(sheet.title, row, column)] = anchor_value
                    if anchor not in seen:
                        seen.add(anchor)
                        if anchor_value is not None:
                            self.cells.append(SourceCell(sheet.title, anchor[0], anchor[1], anchor_value))


def normalize_value(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def parse_coordinate(coordinate: str) -> tuple[int, int]:
    match = COORDINATE_PATTERN.fullmatch(coordinate.strip())
    if not match:
        raise ValueError(f"Invalid Excel coordinate: {coordinate}")
    letters, row_text = match.groups()
    column = 0
    for letter in letters.upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(row_text) - 1, column - 1


def cell_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value).casefold()).strip()


def is_tag_header(value: Any) -> bool:
    text = cell_text(value)
    if "document" in text or CHINESE_FILE in text:
        return False
    if PIPE_NUMBER in text or "pipe name" in text:
        return False
    if TAG_NO in text or re.search(r"\btag\s*no\.?\b", text):
        return True
    return False


def is_pid_header(value: Any) -> bool:
    text = cell_text(value)
    return bool(
        PID_NO.casefold() in text
        or "\u0050\u0049\u0044\u56fe\u53f7".casefold() in text
        or "\u0050\u0026\u0049\u0044\u56fe\u53f7".casefold() in text
        or re.search(r"\bp\s*&?\s*id\s*no\.?\b", text)
        or re.search(r"\bpid\s*no\.?\b", text)
    )


def is_document_header(value: Any) -> bool:
    text = cell_text(value)
    return bool(
        "document" in text
        or "\u6570\u636e\u8868\u53f7" in text
        or "\u56fe\u7eb8\u6587\u4ef6\u53f7" in text
        or "\u6587\u4ef6\u7f16\u53f7" in text
    )


def looks_like_pid(value: Any) -> bool:
    return isinstance(value, str) and bool(PID_PATTERN.search(value.strip()))


def looks_like_tag(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    return bool(text and text.upper() != "N/A" and not looks_like_pid(text) and TAG_PATTERN.fullmatch(text))


def looks_like_extracted_tag(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    return bool(text and text.upper() != "N/A" and not looks_like_pid(text))


def infer_pid_header(cells: list[SourceCell], values: dict[tuple[int, int], Any], tag_header: SourceCell) -> SourceCell | None:
    candidate_counts: dict[int, int] = {}
    for (row, column), value in values.items():
        if row <= tag_header.row or column == tag_header.column:
            continue
        if is_document_header(values.get((tag_header.row, column))):
            continue
        if looks_like_extracted_tag(values.get((row, tag_header.column))) and looks_like_pid(value):
            candidate_counts[column] = candidate_counts.get(column, 0) + 1
    if not candidate_counts:
        return None
    column = max(candidate_counts, key=lambda item: (candidate_counts[item], -abs(item - tag_header.column)))
    return SourceCell(cells[0].sheet, tag_header.row, column, "PID\u56fe\u53f7")


def source_tag_pid_pairs(workbook: SourceWorkbook) -> set[tuple[str, str]]:
    by_sheet: dict[str, list[SourceCell]] = {}
    for cell in workbook.cells:
        by_sheet.setdefault(cell.sheet, []).append(cell)

    pairs: set[tuple[str, str]] = set()
    for cells in by_sheet.values():
        values = {(cell.row, cell.column): cell.value for cell in cells}
        tag_headers = [cell for cell in cells if is_tag_header(cell.value)]
        pid_headers = [cell for cell in cells if is_pid_header(cell.value)]
        for tag_header in tag_headers:
            same_row = [cell for cell in pid_headers if cell.row == tag_header.row]
            nearby = [cell for cell in pid_headers if abs(cell.row - tag_header.row) <= 2]
            inferred = [] if same_row else [header for header in [infer_pid_header(cells, values, tag_header)] if header]
            for pid_header in same_row or inferred or nearby[:1]:
                header_row = max(tag_header.row, pid_header.row)
                table_pairs: set[tuple[str, str]] = set()
                for row in sorted({row for row, _ in values if row > header_row}):
                    tag = values.get((row, tag_header.column))
                    pid = values.get((row, pid_header.column))
                    if looks_like_extracted_tag(tag) and looks_like_pid(pid):
                        match = PID_PATTERN.search(pid.strip())
                        table_pairs.add((tag.strip(), match.group(0)))
                if table_pairs:
                    pairs.update(table_pairs)
                    return pairs
    return pairs


def extracted_tag_pid_pairs(extracted_json: dict[str, Any]) -> set[tuple[str, str]]:
    rows = extracted_json.get(DETAIL_ROWS) or []
    return {
        (row.get(TAG_NO), row.get(PID_NO))
        for row in rows
        if row.get(TAG_NO) and row.get(PID_NO)
    }


def assert_file_info_matches_source(workbook_path: Path, extracted_json: dict[str, Any]) -> None:
    file_info = extracted_json.get(FILE_INFO) or {}
    assert file_info.get(FILENAME) == workbook_path.name
    assert file_info.get(TAG_RECORD_COUNT) == len(extracted_json.get(DETAIL_ROWS) or [])
    assert file_info.get(TAG_RECORD_COUNT) == len(extracted_json.get(BY_TAG) or {})


def assert_coordinate_records_match_source(workbook: SourceWorkbook, extracted_json: dict[str, Any]) -> None:
    for record in extracted_json.get("records") or []:
        sheet = record["sheet"]
        assert record["field_name"] == workbook.value_at(sheet, record["field_cell"]), record
        assert record["value"] == workbook.value_at(sheet, record["value_cell"]), record


def workbook_paths() -> list[Path]:
    return sorted(path for path in TEST_DATA_DIR.iterdir() if path.suffix.lower() in EXCEL_SUFFIXES)


@pytest.mark.parametrize("workbook_path", workbook_paths(), ids=lambda path: path.name)
def test_extracted_json_matches_source_workbook(workbook_path: Path) -> None:
    source_workbook = SourceWorkbook(workbook_path)
    extracted_json = server.extract_excel(workbook_path)

    assert_file_info_matches_source(workbook_path, extracted_json)
    assert_coordinate_records_match_source(source_workbook, extracted_json)

    expected_pairs = source_tag_pid_pairs(source_workbook)
    actual_pairs = extracted_tag_pid_pairs(extracted_json)
    assert actual_pairs == expected_pairs, (
        f"{workbook_path.name}: Tag/PID pairs differ. "
        f"missing={sorted(expected_pairs - actual_pairs)[:10]}, "
        f"extra={sorted(actual_pairs - expected_pairs)[:10]}, "
        f"expected_count={len(expected_pairs)}, actual_count={len(actual_pairs)}"
    )
