"""Regression coverage for the filter housing/core summary workbook."""

from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from src import server
from src.equipment_list_writer import (
    clean_source_file_name,
    write_equipment_list_from_files,
)


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "工艺" / "Data Sheet" / "05 Filter-Sartorius" / (
    "PP24-0372-T-000316_过滤器滤壳滤芯汇总清单.xls"
)


@pytest.mark.parametrize("model_header", ["型号", "Model Number 型号", "MODEL NO."])
def test_summary_model_column_is_not_a_public_model(tmp_path: Path, model_header: str) -> None:
    source = tmp_path / "0036_filter_summary.xlsx"
    book = Workbook()
    cover = book.active
    cover.title = "Frontpage"
    cover.append(["Document Name", "Document No."])
    cover.append(["过滤器滤壳滤芯汇总清单", "PP24-0372-T-000316"])
    summary = book.create_sheet("汇总")
    summary.append(["序号", "类型", model_header, "物料编码", "数据表号"])
    summary.append([1, "过滤器滤壳", "7S10LEY03058-10NN", "SHELL-001", "SHELL-DOC"])
    summary.append([2, "过滤器滤芯", "5182507T0-GA", "CORE-002", "CORE-DOC"])
    details = book.create_sheet("清单")
    details.append(["Tag No. 位号", "PID No. 图号", "滤壳物料编码", "滤芯物料编码"])
    details.append(["MP13-FG501", "PP24-0372-T-000003", "SHELL-001", "CORE-002"])
    book.save(source)

    extracted = server.extract_excel(source)
    assert extracted["公共参数"]["型号"] is None
    assert extracted["关联明细"][0]["字段"]["滤壳物料编码"] == "SHELL-001"
    assert extracted["关联明细"][0]["字段"]["滤芯物料编码"] == "CORE-002"
    output = tmp_path / "result.xlsx"
    result = write_equipment_list_from_files([source], output_path=output)
    sheet = load_workbook(output).active
    assert result.written_rows == 1
    assert sheet.cell(4, 18).value is None
    assert sheet.cell(4, 19).value == "PP24-0372-T-000316"
    assert result.report["rows"][0]["field_sources"]["19"] == "public.文件编号"


def test_model_key_value_row_still_works(tmp_path: Path) -> None:
    source = tmp_path / "datasheet.xlsx"
    book = Workbook()
    book.active.append(["型号", "AB-100", "物料编码", "CODE-001"])
    book.save(source)
    assert server.extract_excel(source)["公共参数"]["型号"] == "AB-100"


def test_generic_document_name_uses_datasheet_title(tmp_path: Path) -> None:
    source = tmp_path / "PP24-0372-T-000327_电加热套_5''.xlsx"
    book = Workbook()
    cover = book.active
    cover.title = "Frontpage"
    cover.append(["Document Name"])
    cover.append(["Non-Control Component"])
    data = book.create_sheet("DataSheet")
    data.append(["DATASHEET\nFilter-Electric Heat Tracing"])
    book.save(source)

    extracted = server.extract_excel(source)
    assert extracted["公共参数"]["文档名称"] == "Non-Control Component"
    assert extracted["公共参数"]["设备名称"] == "Filter-Electric Heat Tracing"


def test_generic_document_name_falls_back_to_filename(tmp_path: Path) -> None:
    source = tmp_path / "PP24-0372-T-000327_电加热套_5''.xlsx"
    book = Workbook()
    book.active.append(["Document Name"])
    book.active.append(["Non-Control Component"])
    book.save(source)

    extracted = server.extract_excel(source)
    assert extracted["公共参数"]["设备名称"] == "电加热套_5''"


@pytest.mark.parametrize("prefix", ["003_", "0036_", "10000_"])
def test_generated_upload_prefix_is_not_part_of_source_name(prefix: str) -> None:
    name = "PP24-0372-T-000316_过滤器滤壳滤芯汇总清单.xls"
    assert clean_source_file_name(prefix + name) == name


@pytest.mark.skipif(not SOURCE.exists(), reason="Real filter workbook is not installed")
def test_000316_does_not_use_summary_headers_as_public_values(tmp_path: Path) -> None:
    output = tmp_path / "Equipment_List_000316.xlsx"
    summary = write_equipment_list_from_files(
        [SOURCE],
        ROOT / "templates" / "Equipment_List.xls",
        output,
        ROOT / "rules" / "equipment-list-mapping.json",
    )

    sheet = load_workbook(output, data_only=True).active
    assert summary.written_rows == 55
    assert sheet.max_row == 58
    assert sheet.cell(4, 2).value == "MP13-FG501"
    assert sheet.cell(4, 9).value == "PP24-0372-T-000003"
    for row in range(4, 59):
        assert sheet.cell(row, 18).value in (None, "")
        assert sheet.cell(row, 19).value == "PP24-0372-T-000316"
    extracted = server.extract_excel(SOURCE)
    fields = extracted["关联明细"][0]["字段"]
    assert fields["滤壳物料编码"] == "XL2480742AT0001"
    assert fields["滤芯物料编码"] == "XL2480742AT0004"
