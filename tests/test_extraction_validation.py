import json

import pytest
from openpyxl import Workbook, load_workbook

from src.valve_parser import parse_valve_workbook
from src.extraction_validation import validate_design_fields
from src.equipment_list_writer import write_equipment_list_from_extractions, clean_source_file_name, load_mapping, DEFAULT_MAPPING, resolve_value_with_source


@pytest.mark.parametrize('p,t,expected,status', [
    ('150℃', '10barg', ('10barg', '150℃'), 'corrected'),
    ('150/170 °C', '6/10 bar-g', ('6/10 bar-g', '150/170 °C'), 'corrected'),
    ('10 barg', '-10/150°C', ('10 barg', '-10/150°C'), None),
    (0.7, 170, (0.7, 170), None),
    (150, 10, (150, 10), None),
    ('150℃', None, (None, None), 'needs_review'),
    ('150℃', 170, (None, 170), 'needs_review'),
    ('6 bar', '10 barg', ('6 bar', None), 'needs_review'),
])
def test_unit_evidence_only(p, t, expected, status):
    fields = {'设计压力': p, '设计温度': t}
    issues = validate_design_fields(fields, '公共参数')
    assert (fields['设计压力'], fields['设计温度']) == expected
    assert (issues[0]['status'] if issues else None) == status
    if issues:
        assert issues[0]['original'] == {'设计压力': p, '设计温度': t}


def test_filter_design_and_metadata_end_to_end(tmp_path):
    source = tmp_path / '339ba0b28a5c_PP26-0086-T-000004_Filter housing.xlsx'
    b = Workbook()
    s = b.active
    s.title = 'Data sheet英文'
    s.append(['Document No.'])
    s.append(['Approved by'])
    s.append(['Design Temperature', '10barg'])
    s.append(['Design Pressure', '150℃'])
    d = b.create_sheet('清单')
    d.append(['Tag No.', 'PID No.'])
    d.append(['RFPU-FL001', 'PID-001'])
    b.save(source)
    parsed = parse_valve_workbook(source)
    assert parsed['文件编号'] == 'PP26-0086-T-000004'
    assert parsed['设备名称'] == 'Filter housing'
    assert parsed['设计压力'] == '1'
    assert parsed['设计温度'] == '150'
    assert parsed['字段校验'][0]['original']['设计压力'] == '150'
    data = {'公共参数': {k:v for k,v in parsed.items() if k != '关联明细'}, '关联明细': parsed['关联明细'], 'source_file': source.name}
    data = json.loads(json.dumps(data, ensure_ascii=False))
    template = tmp_path / 'template.xlsx'
    Workbook().save(template)
    out = tmp_path / 'result.xlsx'
    report = write_equipment_list_from_extractions([(source, data)], template, out)
    ws = load_workbook(out).active
    assert ws['C4'].value == 'Filter housing'
    assert ws['S4'].value == 'PP26-0086-T-000004'
    assert ws['O4'].value == '1'
    assert ws['P4'].value == '150'
    assert report.report['rows'][0]['validation_issues']


def test_detail_name_header_not_public_value(tmp_path):
    source = tmp_path / '746226b9bfac_PP26-0086-T-000006_疏水阀-List.xlsx'
    b = Workbook()
    s = b.active
    s.title = '清单'
    s.append(['Tag No.', 'PID No.', 'EQUIPMENT NAME\n设备名称', 'EQUIPMENT DESCRIPTION\n设备描述'])
    s.append(['ST-001', 'PID-001', '疏水阀', '热静力式'])
    b.save(source)
    parsed = parse_valve_workbook(source)
    assert parsed['设备名称'] is None
    assert parsed['文档名称'] is None
    context = {'public': parsed, 'detail': parsed['关联明细'][0], 'source_file': source.name}
    assert resolve_value_with_source(load_mapping(DEFAULT_MAPPING)['columns']['3'], context, 1, 3)[0] == '疏水阀'


def test_old_json_invalid_metadata_does_not_win():
    context = {'public': {'设备名称': 'EQUIPMENT DESCRIPTION\n设备描述', '文件编号': 'Approved by'},
               'detail': {'字段': {'Name 名称': '疏水阀'}},
               'source_file': '339ba0b28a5c_PP26-0086-T-000004_Filter.xls'}
    rules = load_mapping(DEFAULT_MAPPING)['columns']
    assert resolve_value_with_source(rules['3'], context, 1, 3)[0] == '疏水阀'
    assert resolve_value_with_source(rules['19'], context, 1, 19)[0] == 'PP26-0086-T-000004'
    assert clean_source_file_name(context['source_file']) == 'PP26-0086-T-000004_Filter.xls'


def test_detail_conflict_does_not_fall_back_to_public():
    fields = {'设计压力': '150℃', '设计温度': 170}
    issues = validate_design_fields(fields, '关联明细[0]')
    context = {'detail': {'字段': fields, '字段校验': issues}, 'public': {'设计压力': '10barg'}}
    rule = load_mapping(DEFAULT_MAPPING)['columns']['15']
    assert resolve_value_with_source(rule, context, 1, 15)[0] is None


def test_detail_swapped_pair_updates_mapping_aliases(tmp_path):
    source = tmp_path / 'detail.xlsx'
    book = Workbook()
    sheet = book.active
    sheet.title = '清单'
    sheet.append(['Tag No.', 'PID No.', '设计压力', '设计温度'])
    sheet.append(['TAG-001', 'PID-001', '150℃', '6 bar-g'])
    sheet.append(['TAG-002', 'PID-002', '10barg', '170℃'])
    book.save(source)
    parsed = parse_valve_workbook(source)
    first, second = parsed['关联明细']
    assert first['字段']['设计压力'] == '0.6'
    assert first['字段']['DES. CONDITION 设计条件'] == '0.6'
    assert first['字段']['设计温度'] == '150'
    assert first['字段校验'][0]['original']['设计压力'] == '150'
    assert second['字段']['设计压力'] == '1'
    assert second['字段']['设计温度'] == '170'
    assert '字段校验' not in second
