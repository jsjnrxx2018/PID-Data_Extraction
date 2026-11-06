"""Regression tests for multi-row detail headers used by Equipment Lists."""

from pathlib import Path

import pytest

from src.valve_parser import Cell, _extract_tag_pid_pairs, parse_valve_workbook


def test_multiline_detail_headers_are_combined_into_equipment_fields() -> None:
    cells = [
        Cell("清单", 0, 0, "NO.\n序号"),
        Cell("清单", 0, 1, "ITEM NO.\n设备位号"),
        Cell("清单", 0, 2, "EQUIPMENT NAME\n设备名称"),
        Cell("清单", 0, 8, "P&ID NO.\nP&ID图号"),
        Cell("清单", 0, 9, "CONNECTION\n连接"),
        Cell("清单", 0, 12, "OP. CONDITION\n操作条件"),
        Cell("清单", 0, 14, "DES. CONDITION\n设计条件"),
        Cell("清单", 0, 16, "SUPPLY INFORMATION\n供货信息"),
        Cell("清单", 0, 18, "DATA SHEET OR DWG. NO.\n文件号"),
        Cell("清单", 0, 21, "PIPE CLASS.\n管道等级"),
        Cell("清单", 0, 22, "PIPE NAME.\n管线号"),
        Cell("清单", 0, 1, "ITEM NO.\n设备位号"),
        Cell("清单", 1, 9, "形式"),
        Cell("清单", 1, 10, "标准"),
        Cell("清单", 1, 11, "尺寸"),
        Cell("清单", 1, 12, "PRESS.压力"),
        Cell("清单", 1, 13, "TEMP.温度"),
        Cell("清单", 1, 14, "PRESS.压力"),
        Cell("清单", 1, 15, "TEMP.温度"),
        Cell("清单", 1, 16, "SUP'R\n厂家名称"),
        Cell("清单", 1, 17, "MODEL NO.\n型号"),
        Cell("清单", 0, 1, "ITEM NO.\n设备位号"),
        Cell("清单", 0, 8, "P&ID NO.\nP&ID图号"),
        Cell("清单", 2, 9, "STYLE"),
        Cell("清单", 2, 10, "STANDARD"),
        Cell("清单", 2, 11, "SIZE"),
        Cell("清单", 2, 12, "(MPa G)"),
        Cell("清单", 2, 13, "(°C)"),
        Cell("清单", 2, 14, "(MPa G)"),
        Cell("清单", 2, 15, "(°C)"),
        Cell("清单", 3, 0, "1633"),
        Cell("清单", 3, 1, "BH15-ST601"),
        Cell("清单", 3, 8, "PP24-0372-T-000016"),
        Cell("清单", 3, 9, "卡式"),
        Cell("清单", 3, 10, "ASME BPE"),
        Cell("清单", 3, 11, '1"'),
        Cell("清单", 3, 12, "0.3"),
        Cell("清单", 3, 13, 134),
        Cell("清单", 3, 14, 0.7),
        Cell("清单", 3, 15, 170),
        Cell("清单", 3, 16, "Spirax sarco"),
        Cell("清单", 3, 17, "BT6-BH"),
    ]

    row = _extract_tag_pid_pairs(cells)[0]
    fields = row["字段"]

    assert row["位号"] == "BH15-ST601"
    assert row["PID号"] == "PP24-0372-T-000016"
    assert fields["标准"] == "ASME BPE"
    assert fields["尺寸"] == '1"'
    assert fields["操作温度"] == 134
    assert fields["设计温度"] == 170
    assert fields["厂家名称"] == "Spirax sarco"
    assert fields["型号"] == "BT6-BH"


def test_named_detail_sheet_is_preferred_over_summary_sheet() -> None:
    """A summary with tags must not hide the real 清单/List detail table."""
    cells = [
        Cell("汇总", 0, 0, "ITEM NO.\n设备位号"),
        Cell("汇总", 0, 1, "P&ID NO.\nP&ID图号"),
        Cell("汇总", 1, 0, "SUMMARY-TAG"),
        Cell("汇总", 1, 1, "SUMMARY-DRAWING"),
        Cell("清单", 0, 0, "ITEM NO.\n设备位号"),
        Cell("清单", 0, 1, "P&ID NO.\nP&ID图号"),
        Cell("清单", 1, 0, "REAL-TAG"),
        Cell("清单", 1, 1, "REAL-DRAWING"),
    ]

    rows = _extract_tag_pid_pairs(cells)

    assert rows == [
        {
            "序号": 1,
            "位号": "REAL-TAG",
            "PID号": "REAL-DRAWING",
            "字段": {},
        }
    ]


def test_parameter_list_headers_map_pressure_temperature_and_material() -> None:
    cells = [
        Cell("参数表", 0, 1, "Tag No.\n位号"),
        Cell("参数表", 0, 4, "PID No.\nPID号"),
        Cell("参数表", 0, 6, "Fluid\n介质"),
        Cell("参数表", 0, 7, "Viscosity (cP)\n粘度 (cP)"),
        Cell("参数表", 0, 8, "Density\n密度 (kg/m3)"),
        Cell("参数表", 0, 12, "Operation Condition\n操作工况"),
        Cell("参数表", 0, 13, "Operation Condition\n操作工况"),
        Cell("参数表", 1, 12, "Pressure\n压力"),
        Cell("参数表", 1, 13, "Temp.\n温度"),
        Cell("参数表", 0, 3, "Material\n材质"),
        Cell("参数表", 1, 3, "Value\n值"),
        Cell("参数表", 2, 1, "ST-101"),
        Cell("参数表", 2, 3, "316L"),
        Cell("参数表", 2, 4, "P-101"),
        Cell("参数表", 2, 6, "PS"),
        Cell("参数表", 2, 7, "1"),
        Cell("参数表", 2, 8, "1000"),
        Cell("参数表", 2, 12, "0.3"),
        Cell("参数表", 2, 13, "134"),
    ]

    row = _extract_tag_pid_pairs(cells)[0]
    fields = row["字段"]

    assert row["位号"] == "ST-101"
    assert row["PID号"] == "P-101"
    assert fields["Fluid 介质"] == "PS"
    assert fields["Viscosity (cP) 粘度 (cP)"] == "1"
    assert fields["Density 密度 (kg/m3)"] == "1000"
    assert fields["Operation Condition 操作工况 Pressure 压力"] == "0.3"
    assert fields["Operation Condition 操作工况 Temp. 温度"] == "134"


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "PP24-0372-T-000282_Steam Trap-list.xls").exists(),
    reason="Real Steam Trap workbook is not installed",
)
def test_real_steam_trap_file_has_real_model_and_detail_values() -> None:
    source = str(Path(__file__).resolve().parents[1] / "PP24-0372-T-000282_Steam Trap-list.xls")
    extracted = parse_valve_workbook(source)
    fields = extracted["关联明细"][0]["字段"]

    assert extracted["文档名称"] == "Steam Trap-list"
    assert extracted["型号"] is None
    assert fields["标准"] == "ASME BPE"
    assert fields["尺寸"] == '1"'
    assert fields["操作温度"] == "134"
    assert fields["设计温度"] == 170
    assert fields["型号"] == "BT6-BH"
