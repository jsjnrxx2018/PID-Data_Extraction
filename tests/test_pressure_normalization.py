"""Pressure-unit normalization shared by JSON and Equipment List exports."""

import json

import pytest

from openpyxl import Workbook, load_workbook

from src.extraction_validation import normalize_pressure_value, normalize_temperature_value
from src.equipment_list_writer import write_equipment_list_from_extractions
from src.json_documents import _equipment_rows_from_extracted
from src.valve_parser import parse_valve_workbook


def test_pressure_values_are_converted_to_mpa_g():
    assert normalize_pressure_value("6 bar") == "0.6"
    assert normalize_pressure_value("10 barg") == "1"
    assert normalize_pressure_value("6/10 bar-g") == "0.6/1"
    assert normalize_pressure_value("0.7 MPa G") == "0.7"
    assert normalize_temperature_value("25 ℃") == "25"
    assert normalize_temperature_value("0~50°C") == "0~50"


@pytest.mark.parametrize(("pressure", "converted"), [
    ("6 bar", "0.6"),
    ("250000 Pa", "0.25"),
    ("250 kPa", "0.25"),
    ("0.25 MPa G", "0.25"),
])
def test_parser_and_both_exports_convert_pressure_once(tmp_path, pressure, converted):
    book = Workbook()
    sheet = book.active
    sheet.title = "清单"
    sheet.append(["Tag No. 位号", "PID No. PID号", "操作压力", "操作温度"])
    sheet.append(["PRV-001", "PID-001", pressure, "25 ℃"])
    source = tmp_path / "pressure.xlsx"
    book.save(source)

    parsed = parse_valve_workbook(source)
    detail = parsed["关联明细"][0]
    assert detail["字段"]["操作压力"] == converted
    assert "bar" not in json.dumps(parsed, ensure_ascii=False).lower()

    extracted = {"公共参数": {}, "关联明细": parsed["关联明细"], "source_file": source.name}
    template = tmp_path / "template.xlsx"
    Workbook().save(template)
    output = tmp_path / "equipment.xlsx"
    write_equipment_list_from_extractions([(source, extracted)], template, output)
    assert load_workbook(output).worksheets[-1].cell(row=4, column=13).value == converted
    fields = _equipment_rows_from_extracted("demo", source.name, extracted)[0]["equipment_list_fields"]
    assert fields["OP. CONDITION PRESS. / 操作压力"] == converted
