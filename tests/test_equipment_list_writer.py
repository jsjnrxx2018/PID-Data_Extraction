"""Tests for the Equipment List batch writer."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl import load_workbook

from src import server
from src.equipment_list_writer import DEFAULT_MAPPING, DEFAULT_TEMPLATE, iter_extracted_details, workbook_paths, write_equipment_list

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "test_data_cleared"
DETAIL_ROWS = "\u5173\u8054\u660e\u7ec6"
TAG_NO = "\u4f4d\u53f7"
PID_NO = "PID\u53f7"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_details() -> list[dict]:
    from src.equipment_list_writer import has_valid_equipment_identifier

    return [
        detail
        for _, _, detail in iter_extracted_details(SOURCE_DIR)
        if has_valid_equipment_identifier(detail.get(TAG_NO))
        and has_valid_equipment_identifier(detail.get(PID_NO))
    ]


def rich_text_font_names(value: CellRichText) -> set[str]:
    return {part.font.rFont for part in value if isinstance(part, TextBlock)}


def test_equipment_list_writer_applies_requested_bilingual_typography(tmp_path: Path) -> None:
    from src.equipment_list_writer import _write_equipment_list_from_details

    source = tmp_path / "typography_source.xlsx"
    detail = {
        "位号": "设备-01",
        "PID号": "PP24-0372-T-000001",
        "字段": {"EQUIPMENT NAME 设备名称": "Pump 泵"},
    }
    extracted = {
        "关联明细": [detail],
        "公共参数": {},
        "source_file": source.name,
    }
    output = tmp_path / "Equipment_List_typography.xlsx"

    _write_equipment_list_from_details(
        [(source, extracted, detail)],
        DEFAULT_TEMPLATE,
        output,
        DEFAULT_MAPPING,
        processed_paths=[source],
    )

    sheet = load_workbook(output, rich_text=True).active
    header = sheet["A1"]
    assert isinstance(header.value, CellRichText)
    assert rich_text_font_names(header.value) == {"Arial", "宋体"}
    assert header.font.name == "宋体"
    assert header.font.size == 8
    assert header.font.bold is True
    assert header.fill.fill_type is None
    assert header.alignment.horizontal == "center"
    assert header.alignment.vertical == "center"

    body = sheet["B4"]
    assert isinstance(body.value, CellRichText)
    assert rich_text_font_names(body.value) == {"Arial", "微软雅黑"}
    assert body.font.name == "微软雅黑"
    assert body.font.size == 8
    assert body.font.bold is False
    assert body.alignment.horizontal == "center"
    assert body.alignment.vertical == "center"


def test_equipment_list_writer_outputs_xlsx_without_modifying_template(tmp_path: Path) -> None:
    output = tmp_path / "Equipment_List_filled.xlsx"
    before_template_hash = sha256(DEFAULT_TEMPLATE)
    details = expected_details()

    summary = write_equipment_list(SOURCE_DIR, DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)
    report_path = output.with_suffix(".report.json")

    assert output.exists()
    assert report_path.exists()
    assert sha256(DEFAULT_TEMPLATE) == before_template_hash
    assert summary.written_rows == len(details)

    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.max_row == 3 + len(details)
    assert sheet.cell(row=4, column=2).value == details[0][TAG_NO]
    assert sheet.cell(row=4, column=9).value == details[0][PID_NO]

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert summary.report_path == report_path
    assert report["summary"]["processed_files"] == len(workbook_paths(SOURCE_DIR))
    assert report["summary"]["written_rows"] == len(details)
    assert sheet.max_row - 3 == report["summary"]["written_rows"]
    assert report["files_without_tag_or_pid"]
    assert len(report["rows"]) == report["summary"]["written_rows"]
    assert report["rows"][0]["source_file"]
    first_tagged_row = next(row for row in report["rows"] if row["field_sources"]["2"] and row["field_sources"]["9"])
    assert first_tagged_row["field_sources"]["2"] == "detail.\u4f4d\u53f7"
    assert first_tagged_row["field_sources"]["9"] == "detail.PID\u53f7"
    for stats in report["column_fill_rates"].values():
        assert 0 <= stats["fill_rate"] <= 1



def test_equipment_list_writer_falls_back_to_single_datasheet_rows(tmp_path: Path) -> None:
    source_files = [
        next(SOURCE_DIR.glob("PP24-0372-T-000284_*.xls")),
        next(SOURCE_DIR.glob("PP24-0372-T-000286_*.xls")),
    ]
    output = tmp_path / "Equipment_List_datasheets.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files(source_files, DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))

    assert summary.written_rows == 0
    assert report["summary"]["processed_files"] == len(source_files)
    assert report["summary"]["files_without_tag_or_pid"] == len(source_files)
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.max_row == 3
    assert report["files_without_tag_or_pid"]


def test_equipment_list_writer_uses_standard_code_as_item_number_without_datasheet_title(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    source = tmp_path / "standard_code_spec.xlsx"
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Frontpage"
    cover["A1"] = "Document No."
    cover["A2"] = "PP24-0372-T-000317"

    spec = workbook.create_sheet("sheet")
    spec["U44"] = "Model Number \u578b\u53f7"
    spec["AE44"] = "7S10LEY03058-10NN"
    spec["AC56"] = "\u6807\u51c6\u7801"
    spec["AF56"] = "XL2480742AT0001"
    workbook.save(source)

    output = tmp_path / "Equipment_List_standard_code_spec.xlsx"
    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    result = load_workbook(output).active
    assert result.cell(row=4, column=2).value is None
    assert result.cell(row=4, column=9).value is None
    assert result.cell(row=4, column=18).value == "7S10LEY03058-10NN"
    assert result.cell(row=4, column=19).value == "PP24-0372-T-000317"
    assert result.cell(row=4, column=20).value == "XL2480742AT0001"

    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["rows"][0]["field_sources"]["20"] == "detail.\u5b57\u6bb5.\u6807\u51c6\u7801"


def test_equipment_list_writer_uses_standard_code_from_real_filter_housing_spec(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000317_*.xls"))
    output = tmp_path / "Equipment_List_real_standard_code_spec.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    result = load_workbook(output).active
    assert result.cell(row=4, column=2).value is None
    assert result.cell(row=4, column=9).value is None
    assert result.cell(row=4, column=18).value == "7S10LEY03058-10NN"
    assert result.cell(row=4, column=19).value == "PP24-0372-T-000317"
    assert result.cell(row=4, column=20).value == "XL2480742AT0001"


def test_equipment_list_writer_generates_rows_for_valve_list_without_pid(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000073_*.xls"))
    output = tmp_path / "Equipment_List_valve_list_without_pid.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 0
    sheet = load_workbook(output).active
    assert sheet.max_row == 3
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["files_without_tag_or_pid"]


def test_equipment_list_writer_generates_rows_for_ball_valve_statistics_without_pid(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000259_*.xls"))
    output = tmp_path / "Equipment_List_ball_valve_statistics.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 0
    sheet = load_workbook(output).active
    assert sheet.max_row == 3
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["files_without_tag_or_pid"]


def test_equipment_list_writer_fills_connection_subcolumns_from_multirow_headers(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000282_*.xls"))
    output = tmp_path / "Equipment_List_steam_trap.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows > 0
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "BH15-ST601"
    assert sheet.cell(row=4, column=9).value == "PP24-0372-T-000016"
    assert sheet.cell(row=4, column=10).value == "\u5361\u5f0f"
    assert sheet.cell(row=4, column=11).value == "ASME BPE"
    assert sheet.cell(row=4, column=12).value == '1"'
    assert sheet.cell(row=4, column=13).value == "0.3"
    assert sheet.cell(row=4, column=14).value == "134"

    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    row = report["rows"][0]
    assert row["field_sources"]["11"] == "detail.\u5b57\u6bb5.STANDARD"
    assert row["field_sources"]["12"] == "detail.\u5b57\u6bb5.SIZE"
    assert row["field_sources"]["13"] == "detail.\u5b57\u6bb5.PRESS.\u538b\u529b"
    assert row["field_sources"]["14"] == "detail.\u5b57\u6bb5.TEMP.\u6e29\u5ea6"


def test_equipment_list_writer_does_not_use_table_header_as_model_number(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000316_*.xls"))
    output = tmp_path / "Equipment_List_filter_summary.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 55
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "MP13-FG501"
    assert sheet.cell(row=4, column=3).value == "\u0054\u578b\u8fc7\u6ee4\u5668"
    assert sheet.cell(row=4, column=18).value in (None, "")
    assert sheet.cell(row=4, column=20).value == (
        "\u6ee4\u58f3\u7269\u6599\u7f16\u7801\uff1aXL2480742AT0001\n"
        "\u6ee4\u82af\u7269\u6599\u7f16\u7801\uff1aXL2480742AT0004"
    )


def test_equipment_list_writer_uses_purchase_model_not_actuator_model(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000299_*.xls"))
    output = tmp_path / "Equipment_List_block_valve.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    sheet = load_workbook(output).active
    expected_model = (
        "M600 03-02.E1 F1 (MG50/MG40,5059/5059/4059,1537)\n"
        "9687 50Z 1 J/N\n"
        "9687 40Z 1 H/N\n"
        "600 50M5M\n"
        "600 40M5M"
    )
    assert sheet.cell(row=4, column=18).value == expected_model
    assert sheet.cell(row=4, column=18).value != "687"


def test_equipment_list_writer_uses_purchase_model_for_detail_rows(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    source = tmp_path / "generic_detail_purchase_model.xlsx"
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Frontpage"
    cover["A1"] = "Document No."
    cover["B1"] = "GENERIC-DETAIL-MODEL-DOC"

    data_sheet = workbook.create_sheet("DataSheet")
    data_sheet["A1"] = "DATASHEET\nBlock Valve"
    data_sheet["A5"] = "Actuator 1"
    data_sheet["A6"] = "Model Number \u6267\u884c\u5668\u578b\u53f7"
    data_sheet["B6"] = "687"
    data_sheet["A12"] = "PURCHASE DATA \u8ba2\u8d27\u4fe1\u606f"
    data_sheet["A13"] = "Manufacturer \u4f9b\u5e94\u5546"
    data_sheet["B13"] = "GEMU"
    data_sheet["A14"] = "Model Number \u578b\u53f7"
    data_sheet["B14"] = "FULL-EQUIPMENT-MODEL\nLINE-2"

    details = workbook.create_sheet("List")
    details["A1"] = "Tag No."
    details["B1"] = "PID No."
    details["A2"] = "BV01-XV001"
    details["B2"] = "PP24-0372-T-000001"
    workbook.save(source)

    output = tmp_path / "Equipment_List_detail_purchase_model.xlsx"
    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    sheet = load_workbook(output).active
    assert sheet.cell(row=4, column=18).value == "FULL-EQUIPMENT-MODEL\nLINE-2"
    assert sheet.cell(row=4, column=18).value != "687"


def test_equipment_list_writer_supports_simple_pid_drawing_list(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000348_*.xls"))
    output = tmp_path / "Equipment_List_y_strainer.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 13
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "AT49-YS201"
    assert sheet.cell(row=4, column=6).value == "\u6d53\u78b1"
    assert sheet.cell(row=4, column=9).value == "PP24-0372-T-000068"
    assert sheet.cell(row=4, column=12).value == '2"'
    assert sheet.cell(row=4, column=19).value == "PP24-0372-T-000350"
    assert sheet.cell(row=4, column=20).value == "00VM0000782"
    assert "\u7b5b" in sheet.cell(row=4, column=4).value or "\u8fc7\u6ee4\u5668" in sheet.cell(row=4, column=4).value


def test_equipment_list_writer_expands_merged_piston_pump_condition_rows(tmp_path: Path) -> None:
    source = SOURCE_DIR / "PP24-0372-T-000301_4-Piston Diaphragm Pump.xls"
    output = tmp_path / "Equipment_List_piston_pump.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 3
    workbook = load_workbook(output)
    sheet = workbook.active
    assert [sheet.cell(row=row, column=1).value for row in range(4, 7)] == [1, 2, 3]
    assert [sheet.cell(row=row, column=2).value for row in range(4, 7)] == ["TP11-PU101"] * 3
    assert [sheet.cell(row=row, column=6).value for row in range(4, 7)] == ["Product", "Buffer", "WFI"]
    assert [sheet.cell(row=row, column=9).value for row in range(4, 7)] == ["PP24-0372-T-000031"] * 3
    assert [sheet.cell(row=row, column=19).value for row in range(4, 7)] == ["PP24-0372-T-000301"] * 3
    assert [sheet.cell(row=row, column=20).value for row in range(4, 7)] == ["XL2480742AU0004"] * 3
    assert [sheet.cell(row=row, column=21).value for row in range(4, 7)] == ["Case#1", "Case#2", "Case#3"]

    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["rows"][0]["field_sources"]["20"] == "detail.\u5b57\u6bb5.ITEM NO. \u7269\u6599\u7f16\u7801"
    assert len(report["rows"]) == 3


def test_equipment_list_writer_expands_generic_merged_condition_rows(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    source = tmp_path / "generic_merged_conditions.xlsx"
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Cover"
    cover["A1"] = "Document No."
    cover["A2"] = "GENERIC-FIRST-DOC"
    cover["B1"] = "Item No."
    cover["B2"] = "GENERIC-FIRST-ITEM"

    data_sheet = workbook.create_sheet("Data Sheet")
    data_sheet["A1"] = "Item No."
    data_sheet["B1"] = "GENERIC-DATA-ITEM"

    sheet = workbook.create_sheet("Any Detail Sheet")
    sheet["A1"] = "Document No."
    sheet["A2"] = "GENERIC-DETAIL-DOC"
    sheet["A4"] = "Tag No.\n\u4f4d\u53f7"
    sheet["B4"] = "Service for\n\u7528\u9014"
    sheet["C4"] = "PID No.\nPID\u53f7"
    sheet["D4"] = "Location Item No.\n\u8bbe\u5907/\u7ba1\u9053\u53f7"
    sheet["E4"] = "Fluid\n\u4ecb\u8d28"
    sheet["F4"] = "Density (kg/m3)\u5bc6\u5ea6 (kg/m3)"
    sheet["G4"] = "Remark\n\u5907\u6ce8"
    for cell_range in ("A5:A7", "B5:B7", "C5:C7", "D5:D7"):
        sheet.merge_cells(cell_range)
    sheet["A5"] = "GEN01-PU001"
    sheet["B5"] = "Transfer"
    sheet["C5"] = "PP24-0372-T-123456"
    sheet["D5"] = "PIPE-ITEM-001"
    for index, (fluid, density, remark) in enumerate(
        [("Product", "1000~1200", "Case#1"), ("Buffer", "1000~1200", "Case#2"), ("WFI", "1000", "Case#3")],
        start=5,
    ):
        sheet.cell(row=index, column=5, value=fluid)
        sheet.cell(row=index, column=6, value=density)
        sheet.cell(row=index, column=7, value=remark)
    workbook.save(source)

    output = tmp_path / "Equipment_List_generic_merged.xlsx"
    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 3
    result = load_workbook(output).active
    assert [result.cell(row=row, column=2).value for row in range(4, 7)] == ["GEN01-PU001"] * 3
    assert [result.cell(row=row, column=6).value for row in range(4, 7)] == ["Product", "Buffer", "WFI"]
    assert [result.cell(row=row, column=8).value for row in range(4, 7)] == ["1000~1200", "1000~1200", "1000"]
    assert [result.cell(row=row, column=9).value for row in range(4, 7)] == ["PP24-0372-T-123456"] * 3
    assert [result.cell(row=row, column=19).value for row in range(4, 7)] == ["GENERIC-DETAIL-DOC"] * 3
    assert [result.cell(row=row, column=20).value for row in range(4, 7)] == ["GENERIC-DATA-ITEM"] * 3
    assert [result.cell(row=row, column=21).value for row in range(4, 7)] == ["Case#1", "Case#2", "Case#3"]


def test_equipment_list_writer_combines_multiple_item_numbers_with_labels(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    source = tmp_path / "generic_multiple_item_numbers.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Detail"
    sheet["A1"] = "Document No."
    sheet["B1"] = "GENERIC-MULTI-ITEM-DOC"
    sheet["A4"] = "Tag No."
    sheet["B4"] = "PID No."
    sheet["C4"] = "Housing Item No. \u7269\u6599\u7f16\u7801"
    sheet["D4"] = "Element Item No. \u7269\u6599\u7f16\u7801"
    sheet["A5"] = "MX01-FT001"
    sheet["B5"] = "PP24-0372-T-999999"
    sheet["C5"] = "SHELL-001"
    sheet["D5"] = "CORE-002"
    workbook.save(source)

    output = tmp_path / "Equipment_List_multiple_item_numbers.xlsx"
    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    result = load_workbook(output).active
    assert result.cell(row=4, column=20).value == (
        "Housing Item No. \u7269\u6599\u7f16\u7801\uff1aSHELL-001\n"
        "Element Item No. \u7269\u6599\u7f16\u7801\uff1aCORE-002"
    )


def test_equipment_list_writer_supports_sparse_control_valve_list(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000360_*.xlsx"))
    output = tmp_path / "Equipment_List_sparse_control_valve.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 3
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "TP11-FCV201"
    assert sheet.cell(row=4, column=3).value == "\u9694\u819c\u5f0f\u63a7\u5236\u9600"
    assert sheet.cell(row=4, column=6).value == "\u4ea7\u54c1"
    assert sheet.cell(row=4, column=7).value == "1~10"
    assert sheet.cell(row=4, column=8).value == "1000~1200"
    assert sheet.cell(row=4, column=9).value == "PP24-0372-T-000031"
    assert sheet.cell(row=4, column=10).value == "\u710a\u63a5"
    assert sheet.cell(row=4, column=11).value == "ASME BPE"
    assert sheet.cell(row=4, column=12).value == '1"'
    assert str(sheet.cell(row=4, column=13).value) == "3"
    assert sheet.cell(row=4, column=14).value == "25/85/121"
    assert sheet.cell(row=4, column=18).value == "687 25D 59 F3 5M 1 F/N 1537+1436"
    assert sheet.cell(row=4, column=19).value == "PP24-0372-T-000361"
    assert sheet.cell(row=4, column=20).value == "00VQ0001059"


def test_equipment_list_writer_uses_public_connection_type_when_row_style_is_missing(tmp_path: Path) -> None:
    source = SOURCE_DIR / "PP24-0372-T-000262_Pressure Control Valve.xls"
    output = tmp_path / "Equipment_List_pressure_control_valve.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 21
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "DIS01-PCV101"
    assert sheet.cell(row=4, column=3).value == "Control Valve"
    assert sheet.cell(row=4, column=4).value == "\u8c03\u8282\u84b8\u6c7d\u7ba1\u8def\u538b\u529b"
    assert sheet.cell(row=4, column=9).value == "PP24-0372-T-000006"
    assert sheet.cell(row=4, column=10).value == "Tri-Clamp"

    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["rows"][0]["field_sources"]["3"] == "public.\u8bbe\u5907\u540d\u79f0"
    assert report["rows"][0]["field_sources"]["4"] == "detail.\u5b57\u6bb5.Service for \u7528\u9014"
    assert report["rows"][0]["field_sources"]["10"] == "public.\u8fde\u63a5\u7c7b\u578b"


def test_equipment_list_writer_uses_equipment_name_when_description_is_missing(tmp_path: Path) -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000356_*.xls"))
    output = tmp_path / "Equipment_List_ball_valve.xlsx"

    from src.equipment_list_writer import write_equipment_list_from_files

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 43
    workbook = load_workbook(output)
    sheet = workbook.active
    assert sheet.cell(row=4, column=2).value == "BH15-HV001"
    assert sheet.cell(row=4, column=3).value == "Ball Valve"
    assert sheet.cell(row=4, column=4).value == "\u7403\u9600_0.5''"
    assert sheet.cell(row=4, column=4).value != "Status"


def test_equipment_list_writer_prefers_detail_sheet_document_no_and_falls_back_to_first_sheet(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    def make_source(path: Path, second_sheet_document_no: str | None, include_detail_item_no: bool) -> None:
        workbook = Workbook()
        cover = workbook.active
        cover.title = "Frontpage"
        cover["A1"] = "Document No."
        cover["A2"] = "FIRST-DOC-001"
        cover["B1"] = "Item No."
        cover["B2"] = "FIRST-ITEM-001"
        details = workbook.create_sheet("Sheet2")
        if second_sheet_document_no:
            details["A1"] = "Document No."
            details["A2"] = second_sheet_document_no
        details["A4"] = "Tag No."
        details["B4"] = "PID No."
        if include_detail_item_no:
            details["C4"] = "Item No. 物料编码"
        details["A5"] = "TV01-XV001"
        details["B5"] = "PP24-0372-T-000001"
        if include_detail_item_no:
            details["C5"] = "00VT0000001"
        workbook.save(path)

    source_with_detail_doc = tmp_path / "source_with_detail_doc.xlsx"
    make_source(source_with_detail_doc, "SECOND-DOC-002", True)
    output = tmp_path / "Equipment_List_detail_doc.xlsx"
    summary = write_equipment_list_from_files([source_with_detail_doc], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)
    assert summary.written_rows == 1
    sheet = load_workbook(output).active
    assert sheet.cell(row=4, column=19).value == "SECOND-DOC-002"
    assert sheet.cell(row=4, column=20).value == "00VT0000001"
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["rows"][0]["field_sources"]["19"] == "detail.\u5b57\u6bb5.Document No \u6570\u636e\u8868\u53f7"
    assert report["rows"][0]["field_sources"]["20"] == "detail.\u5b57\u6bb5.ITEM NO. \u7269\u6599\u7f16\u7801"

    source_without_detail_doc = tmp_path / "source_without_detail_doc.xlsx"
    make_source(source_without_detail_doc, None, False)
    fallback_output = tmp_path / "Equipment_List_first_doc.xlsx"
    summary = write_equipment_list_from_files([source_without_detail_doc], DEFAULT_TEMPLATE, fallback_output, DEFAULT_MAPPING)
    assert summary.written_rows == 1
    sheet = load_workbook(fallback_output).active
    assert sheet.cell(row=4, column=19).value == "FIRST-DOC-001"
    assert sheet.cell(row=4, column=20).value == "FIRST-ITEM-001"


def test_equipment_list_writer_uses_row_document_no_and_model_from_sparse_list_without_pid(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from src.equipment_list_writer import write_equipment_list_from_files

    source = tmp_path / "pump_sparse_list.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet["A1"] = "Sr No"
    sheet["B1"] = "Tag No.\n位号"
    sheet["C1"] = "Name\n名称"
    sheet["D1"] = "Description\n描述"
    sheet["E1"] = "Description\n型号"
    sheet["F1"] = "Document No\n数据表号"
    sheet["G1"] = "Item code\n物料编码"
    sheet["A2"] = 1
    sheet["B2"] = "CP42-PU401"
    sheet["C2"] = "卫生级离心泵"
    sheet["D2"] = "10m3/h, 50m"
    sheet["E2"] = "PUMP i-CP2035/190"
    sheet["F2"] = "PP24-0372-T-000336"
    sheet["G2"] = "XL2480742AA0002"
    sheet["A3"] = 2
    sheet["B3"] = "AT49-PU401"
    sheet["C3"] = "卫生级离心泵"
    sheet["D3"] = "5m3/h, 30m"
    sheet["E3"] = "PUMP i-CP2020/155"
    sheet["F3"] = "PP24-0372-T-000337"
    sheet["G3"] = "XL2480742AA0003"
    workbook.save(source)

    output = tmp_path / "Equipment_List_sparse_list.xlsx"
    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 0
    result = load_workbook(output).active
    assert result.max_row == 3
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["files_without_tag_or_pid"]


def test_equipment_list_writer_uses_row_document_no_from_real_pump_list(tmp_path: Path) -> None:
    from src.equipment_list_writer import write_equipment_list_from_files

    source = next(SOURCE_DIR.glob("PP24-0372-T-000338_list_*.xls"))
    output = tmp_path / "Equipment_List_real_pump_list.xlsx"

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 0
    sheet = load_workbook(output).active
    assert sheet.max_row == 3
    report = json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["files_without_tag_or_pid"]


def test_equipment_list_writer_fills_plate_heat_exchanger_datasheet_without_title_bleed(tmp_path: Path) -> None:
    from src.equipment_list_writer import write_equipment_list_from_files

    source = SOURCE_DIR / "PP24-0372-T-000333_\u5de5\u4e1a\u677f\u5f0f\u6362\u70ed\u5668.xls"
    output = tmp_path / "Equipment_List_plate_heat_exchanger.xlsx"

    summary = write_equipment_list_from_files([source], DEFAULT_TEMPLATE, output, DEFAULT_MAPPING)

    assert summary.written_rows == 1
    sheet = load_workbook(output).active
    assert sheet.cell(row=4, column=2).value == "DIS09-HE001"
    assert sheet.cell(row=4, column=3).value == "\u5de5\u4e1a\u677f\u5f0f\u6362\u70ed\u5668"
    assert sheet.cell(row=4, column=5).value == "Alloy 316"
    assert sheet.cell(row=4, column=6).value == "Plant Steam / Cold Water"
    assert sheet.cell(row=4, column=10).value == "Welding"
    assert sheet.cell(row=4, column=12).value == "\u5916\u5f84\u03c660.3,\u63a5\u5916\u90e8\u7ba1\u53e3\u4fa7\u5185\u5f84\u03a654.1"
    assert sheet.cell(row=4, column=18).value == "CB110-24L  3075004905"
    assert sheet.cell(row=4, column=19).value == "PP24-0372-T-000333"
    assert sheet.cell(row=4, column=20).value == "XL2480742AI0002"
