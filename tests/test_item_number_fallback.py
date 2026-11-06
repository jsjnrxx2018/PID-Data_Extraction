"""Material/item number extraction and Equipment List mapping regressions."""

import json
from pathlib import Path

from openpyxl import Workbook, load_workbook

from src.equipment_list_writer import (
    DEFAULT_MAPPING,
    ensure_equipment_detail_fields,
    write_equipment_list_from_extractions,
)
from src.valve_parser import parse_valve_workbook


def _make_workbook(path: Path, *, front_item: str | None = None, list_item: str | None = None) -> None:
    book = Workbook()
    front = book.active
    front.title = "Frontpage"
    if front_item is not None:
        front["A1"] = "Item No."
        front["B1"] = front_item

    detail = book.create_sheet("清单")
    headers = ["Tag No. 位号", "PID No. PID号", "Equipment Name 设备名称"]
    if list_item is not None:
        headers.append("Item code 物料编码")
    detail.append(headers)
    values = ["BV-101", "PP26-0086-T-000001", "Block Valve"]
    if list_item is not None:
        values.append(list_item)
    detail.append(values)
    book.save(path)


def test_list_item_number_is_canonicalized_and_wins_over_previous_sheet(tmp_path: Path) -> None:
    source = tmp_path / "list_item.xlsx"
    _make_workbook(source, front_item="FRONT-ITEM", list_item="LIST-ITEM")

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "LIST-ITEM"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["reason"] == "明细 Sheet 直接提取"
    assert "_source_sheet" not in detail

    template = tmp_path / "template.xlsx"
    Workbook().save(template)
    output = tmp_path / "equipment_list.xlsx"
    write_equipment_list_from_extractions(
        [(source, {"公共参数": {}, "关联明细": parsed["关联明细"], "source_file": source.name})],
        template,
        output,
        DEFAULT_MAPPING,
    )
    assert load_workbook(output).active.cell(row=4, column=20).value == "LIST-ITEM"


def test_previous_sheet_item_no_is_used_when_list_has_no_item_number(tmp_path: Path) -> None:
    source = tmp_path / "previous_sheet_item.xlsx"
    _make_workbook(source, front_item="FRONT-ITEM", list_item=None)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "FRONT-ITEM"
    evidence = detail["字段依据"]["ITEM NO. 物料编码"]
    assert evidence["sheet"] == "Frontpage"
    assert evidence["reason"] == "明细 Sheet 无物料编码，回溯前序 Sheet 的 Item No."


def test_list_sheet_public_item_no_beats_datasheet_item_code(tmp_path: Path) -> None:
    source = tmp_path / "list_public_item.xlsx"
    book = Workbook()
    front = book.active
    front.title = "Frontpage"
    datasheet = book.create_sheet("DataSheet1数据表")
    datasheet["A1"] = "item code"
    datasheet["B1"] = 526489
    list_sheet = book.create_sheet("List中英文")
    list_sheet["A1"] = "Item No. 标准码"
    list_sheet["B1"] = "00VK0000972"
    list_sheet.append(["Tag No. 位号", "PID No. PID号"])
    list_sheet.append(["RFPU-PRV001", "PP26-0086-T-000001"])
    list_sheet.append(["RFPU-PRV002", "PP26-0086-T-000001"])
    book.save(source)

    parsed = parse_valve_workbook(source)
    rows = parsed["关联明细"]

    assert [row["字段"]["ITEM NO. 物料编码"] for row in rows] == ["00VK0000972", "00VK0000972"]
    assert rows[0]["字段依据"]["ITEM NO. 物料编码"]["sheet"] == "List中英文"
    assert rows[0]["字段依据"]["ITEM NO. 物料编码"]["reason"] == "List/清单 Sheet 公共信息区直接提取"


def test_list_standard_code_beats_item_number_from_non_list_detail_sheet(tmp_path: Path) -> None:
    source = tmp_path / "list_standard_code_precedence.xlsx"
    book = Workbook()
    detail_sheet = book.active
    detail_sheet.title = "DataSheet"
    detail_sheet.append(["Tag No. 位号", "PID No. PID号", "Item No. 物料编码"])
    detail_sheet.append(["BV-101", "PP26-0086-T-000001", "DATASHEET-ITEM"])
    list_sheet = book.create_sheet("List中英文")
    list_sheet["A1"] = "标准码"
    list_sheet["B1"] = "00VS0000131"
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "00VS0000131"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["sheet"] == "List中英文"


def test_standard_code_is_canonicalized_as_material_number(tmp_path: Path) -> None:
    source = tmp_path / "standard_code.xlsx"
    book = Workbook()
    list_sheet = book.active
    list_sheet.title = "List中英文"
    list_sheet["A1"] = "标准码"
    list_sheet["B1"] = "00VS0000131"
    list_sheet.append(["Tag No. 位号", "PID No. PID号"])
    list_sheet.append(["BV-101", "PP26-0086-T-000001"])
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "00VS0000131"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["label"] == "标准码"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["reason"] == "List/清单 Sheet 公共信息区直接提取"


def test_standard_code_is_used_from_a_preceding_sheet(tmp_path: Path) -> None:
    source = tmp_path / "previous_standard_code.xlsx"
    book = Workbook()
    front = book.active
    front.title = "Frontpage"
    front["A1"] = "标准码"
    front["B1"] = "00VS0000131"
    detail_sheet = book.create_sheet("清单")
    detail_sheet.append(["Tag No. 位号", "PID No. PID号"])
    detail_sheet.append(["BV-101", "PP26-0086-T-000001"])
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "00VS0000131"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["label"] == "标准码"


def test_standard_code_is_fallback_when_item_no_label_has_no_value(tmp_path: Path) -> None:
    source = tmp_path / "item_no_then_standard_code.xlsx"
    book = Workbook()
    front = book.active
    front.title = "Frontpage"
    front["A1"] = "Item No."
    front["C1"] = "Date"
    front["D1"] = "2025-01-21"
    front["A2"] = "标准码"
    front["B2"] = "00VS0000131"
    detail_sheet = book.create_sheet("清单")
    detail_sheet.append(["Tag No. 位号", "PID No. PID号"])
    detail_sheet.append(["BV-101", "PP26-0086-T-000001"])
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] == "00VS0000131"
    assert detail["字段依据"]["ITEM NO. 物料编码"]["label"] == "标准码"


def test_equipment_writer_promotes_standard_code_alias_from_existing_json() -> None:
    extracted = {
        "关联明细": [{"位号": "BV-101", "PID号": "PP26-0086-T-000001", "字段": {"标准码": "00VS0000131"}}]
    }

    ensure_equipment_detail_fields(extracted)

    assert extracted["关联明细"][0]["字段"]["ITEM NO. 物料编码"] == "00VS0000131"


def test_item_code_header_is_never_written_as_item_number(tmp_path: Path) -> None:
    source = tmp_path / "item_code_header.xlsx"
    _make_workbook(source, front_item="item code")

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]

    assert detail["字段"]["ITEM NO. 物料编码"] is None
    assert "item code" not in json.dumps(parsed, ensure_ascii=False).lower()


def test_item_number_fallback_does_not_read_a_following_sheet(tmp_path: Path) -> None:
    source = tmp_path / "following_sheet_item.xlsx"
    book = Workbook()
    front = book.active
    front.title = "Frontpage"
    detail = book.create_sheet("清单")
    detail.append(["Tag No. 位号", "PID No. PID号"])
    detail.append(["BV-101", "PP26-0086-T-000001"])
    later = book.create_sheet("Later")
    later["A1"] = "Item No."
    later["B1"] = "LATER-ITEM"
    book.save(source)

    parsed = parse_valve_workbook(source)
    assert parsed["关联明细"][0]["字段"]["ITEM NO. 物料编码"] is None
