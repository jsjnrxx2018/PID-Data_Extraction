import json

import pytest
from openpyxl import Workbook, load_workbook

from src import valve_parser
from src.extraction_validation import normalize_pressure_value, normalize_temperature_value
from src.equipment_list_writer import write_equipment_list_from_extractions


CASES = [
    ('N/A', 'N/A', 'N/A'), ('n/a', 'bar', 'N/A'), (' N / A ', '℃', 'N/A'),
    ('NA', 'm3/h', 'N/A'), ('N.A.', 'bar', 'N/A'),
    ('-', 'bar', '-'), ('--', '℃', '--'), ('不适用', 'bar', '不适用'),
    (None, 'bar', None), ('', '℃', None), ('   ', 'm3/h', None),
    (6, 'N/A', 6), (6, ' n / a ', 6), (6, '-', 6), (6, '--', 6),
    (6, '不适用', 6), (6, None, 6), (6, '', 6), (6, '   ', 6),
    (0, 'N/A', 0), (0, 'bar', '0 bar'), ('0', 'bar', '0 bar'),
    (6, 'bar', '6 bar'), (25, '℃', '25 ℃'), ('0~3', 'm3/h', '0~3 m3/h'),
    ('0.02/1', 'cP', '0.02/1 cP'), (1000, 'kg/m3', '1000 kg/m3'),
    ('FV/0.6', 'MPa G', 'FV/0.6 MPa G'), ('6 bar', 'N/A', '6 bar'),
]


@pytest.mark.parametrize('value,unit,expected', CASES)
@pytest.mark.parametrize('name', ['Pressure 压力', 'Temp. 温度', 'Flowrate 流量', 'Density 密度'])
def test_generic_detail_value_unit_pair(value, unit, expected, name):
    headers = {0: (name+' Value 值', name), 1: (name+' Unit 单位',)}
    fields = valve_parser._detail_row_fields(headers, {(4,0):value,(4,1):unit}, 4)
    expected_value = (
        normalize_pressure_value(expected) if name.startswith('Pressure')
        else normalize_temperature_value(expected) if name.startswith('Temp')
        else expected
    )
    assert fields.get(name) == expected_value
    assert fields.get(name+' Value 值') == expected_value
    if name.startswith('Pressure') or name.startswith('Temp'):
        assert fields.get(name+' Unit 单位', '') == ''
    else:
        assert fields.get(name+' Unit 单位') == unit


def test_multirow_workbook_json_and_equipment_list(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = 'List中英文'
    sheet.append(['Tag No.', 'PID No.', 'Operation 操作条件', None, None, None, 'Flowrate 流量', None])
    sheet.merge_cells('C1:F1')
    sheet.merge_cells('G1:H2')
    sheet['C2'] = 'Pressure 压力'
    sheet.merge_cells('C2:D2')
    sheet['E2'] = 'Temp. 温度'
    sheet.merge_cells('E2:F2')
    for c in (1, 2): sheet.merge_cells(start_row=1,end_row=3,start_column=c,end_column=c)
    for c in range(3,9): sheet.cell(3,c,'Value 值' if c%2 else 'Unit单位')
    sheet.append(['DEVICE-1','PID-1','N/A','N/A',25,'℃','N/A','m3/h'])
    sheet.append(['DEVICE-2','PID-2',6,'N/A',0,'N/A','0~3','m3/h'])
    sheet.append(['DEVICE-3','PID-3',0,'bar',134,'℃',0,'m3/h'])
    source = tmp_path/'arbitrary_source.xlsx'
    book.save(source)
    parsed=valve_parser.parse_valve_workbook(source)
    rows=parsed['关联明细']
    assert [r['字段']['操作压力'] for r in rows] == ['N/A',6,'0']
    assert [r['字段']['操作温度'] for r in rows] == ['25',0,'134']
    assert [r['字段']['Flowrate 流量 Value 值'] for r in rows] == ['N/A','0~3 m3/h','0 m3/h']
    data=json.loads(json.dumps({'公共参数': {},'关联明细':rows},ensure_ascii=False))
    template=tmp_path/'template.xlsx'
    Workbook().save(template)
    output=tmp_path/'result.xlsx'
    write_equipment_list_from_extractions([(source,data)],template,output)
    result=load_workbook(output)
    assert [result.active.cell(r,13).value for r in range(4,7)] == ['N/A','6','0']
    assert [result.active.cell(r,14).value for r in range(4,7)] == ['25','0','134']
    result.close()


def test_missing_design_value_is_not_given_a_header_unit():
    from src.extraction_validation import validate_design_fields
    fields = {'设计压力': 'N/A', '设计温度': 170}
    issues = validate_design_fields(fields, '公共参数', {'设计压力': {'unit': '℃'}})
    assert issues == []
    assert fields == {'设计压力': 'N/A', '设计温度': 170}
