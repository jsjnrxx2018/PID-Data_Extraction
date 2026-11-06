"""Pressure-unit normalization shared by JSON and Equipment List exports."""

import json

from openpyxl import Workbook, load_workbook

from src.extraction_validation import normalize_pressure_value, normalize_temperature_value
from src.equipment_list_writer import write_equipment_list_from_extractions
from src.valve_parser import parse_valve_workbook


def test_pressure_values_are_converted_to_mpa_g():
    assert normalize_pressure_value("6 bar") == "0.6"
    assert normalize_pressure_value("10 barg") == "1"
    assert normalize_pressure_value("6/10 bar-g") == "0.6/1"
    assert normalize_pressure_value("0.7 MPa G") == "0.7"
    assert normalize_temperature_value("25 ℃") == "25"
    assert normalize_temperature_value("0~50°C") == "0~50"


def test_parser_and_equipment_list_do_not_emit_bar_pressure(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["Tag No. 位号", "PID No. PID号", "操作压力", "操作温度"])
    sheet.append(["PRV-001", "PID-001", "6 bar", "25 ℃"])
    source = tmp_path / "pressure.xlsx"
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]
    assert detail["字段"]["操作压力"] == "0.6"
    assert "bar" not in json.dumps(parsed, ensure_ascii=False).lower()

    extracted = {"公共参数": {}, "关联明细": parsed["关联明细"], "source_file": source.name}
    template = tmp_path / "template.xlsx"
    Workbook().save(template)
    output = tmp_path / "equipment.xlsx"
    write_equipment_list_from_extractions([(source, extracted)], template, output)
    assert load_workbook(output).active.cell(row=4, column=13).value == "0.6"
