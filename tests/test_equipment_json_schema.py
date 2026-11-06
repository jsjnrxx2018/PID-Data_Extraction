import json

from openpyxl import Workbook

from src.equipment_list_writer import DEFAULT_MAPPING, ensure_equipment_detail_fields, load_mapping
from src.valve_parser import parse_valve_workbook


def test_missing_equipment_list_fields_are_explicit_nulls(tmp_path):
    source = tmp_path / "filter-cartridge.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["ITEM NO. 设备位号", "P&ID NO. P&ID图号", "EQUIPMENT NAME 设备名称", "MATERIAL 材质"])
    sheet.append(["FC-001", "PP-001", "Filter Cartridge", "316L"])
    book.save(source)

    extracted = parse_valve_workbook(source)
    ensure_equipment_detail_fields(extracted)
    fields = extracted["关联明细"][0]["字段"]

    assert fields["MATERIAL 材质"] == "316L"
    assert fields["CONNECTION 连接 形式 STYLE"] is None
    assert fields["CONNECTION 连接"] is None
    assert fields["CONNECTION STYLE 连接型式"] is None
    assert fields["形式"] is None
    assert fields["标准"] is None
    assert fields["尺寸"] is None
    assert fields["MODEL COND. 模型状态"] is None
    assert fields["BLOCK NAME. 图块名"] is None
    assert fields["Handle"] is None


def test_mapping_detail_sources_are_all_present_in_json(tmp_path):
    source = tmp_path / "filter-cartridge.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["ITEM NO. 设备位号", "P&ID NO. P&ID图号"])
    sheet.append(["FC-001", "PP-001"])
    book.save(source)

    extracted = parse_valve_workbook(source)
    ensure_equipment_detail_fields(extracted)
    fields = extracted["关联明细"][0]["字段"]
    mapping = load_mapping(DEFAULT_MAPPING)
    expected = set()
    for rule in mapping["columns"].values():
        sources = rule.get("sources", [])
        if isinstance(sources, str):
            sources = [sources]
        sources = [*sources, *rule.get("append_sources", [])]
        expected.update(source.removeprefix("detail.字段.") for source in sources
                        if source.startswith("detail.字段."))

    assert expected <= set(fields)
    assert all(fields[name] is None for name in expected)
