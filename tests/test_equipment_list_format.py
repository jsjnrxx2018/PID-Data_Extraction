"""Regression tests for the final Equipment List workbook typography."""

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText

from src.equipment_list_writer import (
    DEFAULT_MAPPING,
    DEFAULT_TEMPLATE,
    _write_equipment_list_from_details,
    load_template,
)


def test_equipment_list_uses_requested_fonts_alignment_and_template_geometry(tmp_path: Path) -> None:
    source = tmp_path / "source.xlsx"
    detail = {
        "位号": "P-01",
        "PID号": "PID-01",
        "字段": {"EQUIPMENT NAME 设备名称": "Pump 泵"},
    }
    extracted = {"关联明细": [detail], "公共参数": {}, "source_file": source.name}
    output = tmp_path / "Equipment_List.xlsx"

    _write_equipment_list_from_details(
        [(source, extracted, detail)],
        DEFAULT_TEMPLATE,
        output,
        DEFAULT_MAPPING,
        processed_paths=[source],
    )

    workbook = load_workbook(output, rich_text=True)
    sheet = workbook.active
    template = load_template(DEFAULT_TEMPLATE)

    assert sheet.max_row == 4
    assert len(sheet.merged_cells.ranges) == len(template.merged_ranges)
    for column, width in template.column_widths.items():
        assert sheet.column_dimensions[__import__("openpyxl").utils.get_column_letter(column)].width == width
    for row, height in template.row_heights.items():
        assert sheet.row_dimensions[row].height == height

    header = sheet["A1"]
    content = sheet["C4"]
    assert isinstance(header.value, CellRichText)
    assert isinstance(content.value, CellRichText)
    assert header.font.bold is True and header.font.sz == 8
    assert content.font.bold is False and content.font.sz == 8
    assert header.fill.fill_type is None
    assert content.fill.fill_type is None
    assert header.alignment.horizontal == "center"
    assert header.alignment.vertical == "center"
    assert content.alignment.horizontal == "center"
    assert content.alignment.vertical == "center"

    header_blocks = list(header.value)
    content_blocks = list(content.value)
    assert any(block.font.rFont == "Arial" and block.font.b for block in header_blocks)
    assert any(block.font.rFont == "宋体" and block.font.b for block in header_blocks)
    assert any(block.font.rFont == "Arial" and not block.font.b for block in content_blocks)
    assert any(block.font.rFont == "微软雅黑" and not block.font.b for block in content_blocks)
