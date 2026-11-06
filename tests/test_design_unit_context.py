"""Design-condition validation uses local header/unit evidence, not magnitudes."""
import json

import pytest
from openpyxl import Workbook, load_workbook

from src.valve_parser import parse_valve_workbook
from src.equipment_list_writer import write_equipment_list_from_extractions


@pytest.mark.parametrize('layout', ['label', 'unit_after', 'unit_before', 'below'])
@pytest.mark.parametrize('swapped', [False, True])
def test_public_numeric_values_use_local_units(tmp_path, layout, swapped):
    units = ['℃', 'bar-g'] if swapped else ['MPa G', '℃']
    labels = ['Design Pressure 设计压力', 'Design Temperature 设计温度']
    book = Workbook()
    ws = book.active
    for i, (label, unit, value) in enumerate(zip(labels, units, [150, 10])):
        if layout == 'label':
            ws.append([f'{label} ({unit})', value])
        elif layout == 'unit_after':
            row = i + 1
            ws.cell(row, 1, label)
            ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=3)
            ws.cell(row, 4, value)
            ws.merge_cells(start_row=row, end_row=row, start_column=4, end_column=6)
            ws.cell(row, 7, unit)
        elif layout == 'unit_before':
            ws.append([label, unit, value])
        else:
            ws.cell(1, i + 1, f'{label} ({unit})')
            ws.cell(2, i + 1, value)
    path = tmp_path / 'public.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    if swapped:
        assert (result['设计压力'], result['设计温度']) == ('1', '150')
        issue = result['字段校验'][0]
        assert issue['original'] == {'设计压力': 150, '设计温度': 10}
        assert issue['evidence']['设计压力']['unit'] == '℃'
    else:
        # Unusual values alone do not justify changing a correctly labelled pair.
        assert (result['设计压力'], result['设计温度']) == (150, 10)
        assert '字段校验' not in result


@pytest.mark.parametrize('merged', [False, True])
@pytest.mark.parametrize('swapped', [False, True])
def test_detail_header_units_survive_json_and_excel(tmp_path, merged, swapped):
    units = ['(°C)', '(barg)'] if swapped else ['(MPa G)', '(°C)']
    book = Workbook()
    ws = book.active
    ws.title = '清单'
    start = 4
    if merged:
        ws.cell(start, 1, 'Tag No.')
        ws.cell(start, 2, 'PID No.')
        ws.merge_cells(start_row=start, end_row=start+2, start_column=1, end_column=1)
        ws.merge_cells(start_row=start, end_row=start+2, start_column=2, end_column=2)
        ws.cell(start, 3, 'DES. CONDITION 设计条件')
        ws.merge_cells(start_row=start, end_row=start, start_column=3, end_column=4)
        ws.cell(start+1, 3, 'PRESS.压力')
        ws.cell(start+1, 4, 'TEMP.温度')
        ws.cell(start+2, 3, units[0])
        ws.cell(start+2, 4, units[1])
        data_row = start + 3
    else:
        ws.append(['Tag No.', 'PID No.', f'设计压力 {units[0]}', f'设计温度 {units[1]}'])
        data_row = 2
    for c, v in enumerate(['D-001', 'PID-001', 150, 10], 1):
        ws.cell(data_row, c, v)
    for c, v in enumerate(['D-002', 'PID-002', None, 20], 1):
        ws.cell(data_row+1, c, v)
    path = tmp_path / 'detail.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    detail = result['关联明细'][0]
    expected = ('1', '150') if swapped else (150, 10)
    assert (detail['字段']['设计压力'], detail['字段']['设计温度']) == expected
    assert detail['字段依据']['设计压力']['row'] == data_row
    assert detail['字段依据']['设计压力']['unit'] == ('°C' if swapped else 'MPa G')
    if swapped:
        assert result['关联明细'][1]['字段']['设计温度'] is None
        assert result['关联明细'][1]['字段校验'][0]['status'] == 'needs_review'
    extracted = json.loads(json.dumps({'公共参数': {k:v for k,v in result.items() if k != '关联明细'},
                                     '关联明细': result['关联明细'], 'source_file': path.name}))
    template = tmp_path / 'template.xlsx'
    Workbook().save(template)
    out = tmp_path / 'out.xlsx'
    report = write_equipment_list_from_extractions([(path, extracted)], template, out)
    sheet = load_workbook(out).active
    assert (sheet['O4'].value, sheet['P4'].value) == tuple(map(str, expected))
    assert sheet['O5'].value is None
    if swapped:
        assert sheet['P5'].value is None
        assert report.report['rows'][0]['validation_issues'][0]['evidence']


def test_does_not_borrow_other_field_or_other_row_unit(tmp_path):
    book = Workbook()
    ws = book.active
    ws.append(['Design Pressure', 150, 'Operation Temperature', '℃'])
    ws.append(['Design Temperature', 10, 'Operation Pressure', 'barg'])
    ws.append(['Other information', 'bar-g'])
    path = tmp_path / 'no_evidence.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    assert (result['设计压力'], result['设计温度']) == (150, 10)
    assert '字段校验' not in result


def test_zero_value_and_explicit_value_units_override_header(tmp_path):
    book = Workbook()
    ws = book.active
    ws.append(['Design Pressure (MPa G)', '150℃'])
    ws.append(['Design Temperature (°C)', '0barg'])
    path = tmp_path / 'explicit.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    assert (result['设计压力'], result['设计温度']) == ('0', '150')
    ws['B1'] = 0
    ws['B2'] = 170
    book.save(path)
    result = parse_valve_workbook(path)
    assert result['设计压力'] == 0
    assert '字段校验' not in result


def test_detail_units_are_paired_by_header_and_device_row(tmp_path):
    book = Workbook()
    ws = book.active
    ws.title = 'List中英文'
    ws.append(['Tag No.', 'PID No.', 'Design Pressure', None, 'Design Temperature', None])
    ws.merge_cells('C1:D1')
    ws.merge_cells('E1:F1')
    ws.append([None, None, 'Value 值', 'Unit 单位', 'Value 值', 'Unit 单位'])
    ws.append(['D-1', 'PID-1', 150, '℃', 10, 'barg'])
    ws.append(['D-2', 'PID-2', 0.7, 'MPa G', 170, '℃'])
    path = tmp_path / 'paired.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    first, second = result['关联明细']
    assert (first['字段']['设计压力'], first['字段']['设计温度']) == ('1', '150')
    assert (second['字段']['设计压力'], second['字段']['设计温度']) == ('0.7', '170')
    assert first['字段依据']['设计压力']['unit_cell']['column'] == 4
    assert second['字段依据']['设计压力']['unit_cell']['row'] == 4
    assert '字段校验' not in second
