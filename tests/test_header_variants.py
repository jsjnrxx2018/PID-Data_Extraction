"""Layout-independent extraction tests using real merged workbook cells."""

import json
from pathlib import Path

import pytest
from openpyxl import Workbook

from src.valve_parser import parse_valve_workbook


@pytest.mark.parametrize('reverse', [False, True])
def test_flat_filter_list_to_json_and_equipment_columns(tmp_path, reverse):
    from openpyxl import load_workbook
    from src.equipment_list_writer import write_equipment_list_from_extractions

    headers = ['No.\n序号', 'PID No.\n图号', 'Phase.\n媒介', 'Tag No.\n位号',
               'Name\n名称', 'MOC\n材质', 'Polish\n抛光',
               'CONNECTION STYLE\n连接型式', 'CONNECTION SIZE\n管道连接尺寸',
               '介质粘度', '介质密度', '操作温度', '操作压力', '滤芯数量',
               '滤壳尺寸', '滤孔尺寸', '滤壳物料编码', '滤芯物料编码', '备注']
    data = [1, 'PID-003', 'AA', 'FG-501', 'T型过滤器', '316L', 'EP 0.4um',
            'ASME BPE-TC', '1"', '0.01', '1', '20/130', 3, '单芯', '5"',
            '0.22um', 'SHELL-001', 'CORE-004', '气体过滤器']
    second = [2, 'PID-004', 'PW', 'FG-502', '液体过滤器', '304', None,
              None, None, 0, None, None, 0, None, None, None, None, None, None]
    book = Workbook()
    book.active.title = '清单'
    for row in [headers, data, second]:
        book.active.append(list(reversed(row)) if reverse else row)
    source = tmp_path / 'filter.xlsx'
    book.save(source)
    parsed = parse_valve_workbook(source)
    extracted = {'关联明细': parsed['关联明细'], '公共参数': {}, 'source_file': source.name}
    json_path = tmp_path / 'filter_extracted.json'
    json_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding='utf-8')
    extracted = json.loads(json_path.read_text(encoding='utf-8'))
    fields = extracted['关联明细'][0]['字段']
    assert fields['MEDIUM 介质'] == 'AA'
    assert fields['VISC. (cP) 粘度'] == '0.01'
    assert fields['DENS. 密度 (kg/m³)'] == '1'
    assert fields['滤壳尺寸'] == '5"'
    assert fields['尺寸'] == '1"'
    template = tmp_path / 'template.xlsx'
    template_book = Workbook()
    template_book.active.append(['Equipment List'])
    template_book.save(template)
    output = tmp_path / 'filled.xlsx'
    summary = write_equipment_list_from_extractions([(source, extracted)], template, output)
    ws = load_workbook(output).active
    expected = {2: 'FG-501', 3: 'T型过滤器', 5: '316L', 6: 'AA', 7: '0.01',
                8: '1', 9: 'PID-003', 10: 'ASME BPE-TC', 11: None, 12: '1"',
                13: '3', 14: '20/130', 18: None,
                20: '滤壳物料编码: SHELL-001\n滤芯物料编码: CORE-004',
                21: '气体过滤器\nPolish 抛光: EP 0.4um\n滤芯数量: 单芯\n滤壳尺寸: 5"\n滤孔尺寸: 0.22um'}
    for column, value in expected.items():
        assert ws.cell(4, column).value == value, column
    assert ws.cell(5, 6).value == 'PW'
    assert ws.cell(5, 7).value == '0'
    assert ws.cell(5, 13).value == '0'
    for column in [8, 10, 11, 12, 14, 20, 21]:
        assert ws.cell(5, column).value is None, column
    assert summary.written_rows == 2
    assert summary.report['rows'][0]['field_sources']['20'] == 'detail.字段.滤壳物料编码; detail.字段.滤芯物料编码'


def parameter_workbook(path: Path, reverse: bool = False) -> None:
    book = Workbook()
    ws = book.active
    ws.title = "List中英文"
    ws['A1'] = 'PARAMETER LIST(Non-Control Component) 参数表'
    ws['A2'] = 'Date 日期'
    ws['B2'] = '2025-01-21'
    groups = [
        ('Tag No. 位号', [], ['ST-101']),
        ('PID No. PID号', [], ['PID-001']),
        ('Location(Equipment or Pipe) 安装位置（容器/管道）',
         ['Location Item No. 设备/管道号', 'Size 尺寸', 'Standard 标准', 'Material 材质'],
         ['LINE-101', 'DN25', 'ASME BPE', '316L']),
        ('Fluid 介质', [], ['PS']),
        ('Viscosity (cP) 粘度', [], [1]),
        ('Viscosity Consistency Index (K) 稠度系数k', [], [2]),
        ('Viscosity Behavior Index (n) 稠度指数n', [], [3]),
        ('Density 密度', [], [1000]),
        ('Operation 操作条件', ['Pressure 压力', 'Temp. 温度'], [3, 'bar(g)', 134, '°C']),
        ('Remark 备注', [], ['Material needs review']),
    ]
    if reverse:
        groups.reverse()
    col = 1
    for title, children, data in groups:
        ws.cell(4, col, title)
        width = len(data)
        if width > 1:
            ws.merge_cells(start_row=4, end_row=4, start_column=col, end_column=col + width - 1)
        else:
            ws.merge_cells(start_row=4, end_row=6, start_column=col, end_column=col)
        is_operation = title.startswith('Operation')
        for index, child in enumerate(children):
            child_col = col + index * (2 if is_operation else 1)
            ws.cell(5, child_col, child)
            if is_operation:
                ws.merge_cells(start_row=5, end_row=5, start_column=child_col, end_column=child_col + 1)
                ws.cell(6, child_col, 'Value 值')
                ws.cell(6, child_col + 1, 'Unit单位')
            else:
                ws.merge_cells(start_row=5, end_row=6, start_column=child_col, end_column=child_col)
        for index, value in enumerate(data):
            ws.cell(7, col + index, value)
        col += width
    book.save(path)


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('suffix', ['.xlsx', '.xlsm'])
def test_parameter_list_merge_bounds_units_and_column_order(tmp_path, reverse, suffix):
    path = tmp_path / ('parameter' + suffix)
    parameter_workbook(path, reverse)
    result = parse_valve_workbook(path)
    rows = result['关联明细']
    assert len(rows) == 1
    assert rows[0]['位号'] == 'ST-101'
    assert rows[0]['PID号'] == 'PID-001'
    f = rows[0]['字段']
    assert f['标准'] == 'ASME BPE'
    assert f['尺寸'] == 'DN25'
    assert f['MATERIAL 材质'] == '316L'
    assert f['位号/管线号'] == 'LINE-101'
    assert f['Fluid 介质'] == 'PS'
    assert f['VISC. (cP) 粘度'] == 1
    assert f['DENS. 密度 (kg/m³)'] == 1000
    assert f['操作压力'] == '0.3'
    assert f['操作温度'] == '134'
    assert '设计压力' not in f
    assert '型号' not in f


@pytest.mark.parametrize('with_design', [False, True])
def test_equipment_list_optional_design_group_and_model_status(tmp_path, with_design):
    book = Workbook()
    ws = book.active
    ws.title = '清单'
    ws.append(['ITEM NO. 设备位号', 'P&ID NO. P&ID图号'])
    groups = [('CONNECTION 连接', ['形式 STYLE', '标准 STANDARD', '尺寸 SIZE'], ['TC', 'BPE', 'DN25']),
              ('OP. CONDITION 操作条件', ['PRESS.压力', 'TEMP.温度'], [0, 134])]
    if with_design:
        groups.append(('DES. CONDITION 设计条件', ['PRESS.压力', 'TEMP.温度'], [0.7, 170]))
    groups.append(('SUPPLY INFORMATION 供货信息', ["SUP\'R 厂家名称", 'MODEL NO. 型号'], ['Supplier A', 'MODEL-A']))
    col = 3
    for title, labels, data in groups:
        ws.cell(1, col, title)
        ws.merge_cells(start_row=1, end_row=1, start_column=col, end_column=col+len(labels)-1)
        for i, label in enumerate(labels):
            ws.cell(2, col+i, label)
            ws.cell(4, col+i, data[i])
        col += len(labels)
    ws.cell(1, col, 'MODEL COND. 模型状态')
    ws.cell(4, col, 'Approved')
    ws.cell(1, col+1, 'DATA SHEET OR DWG. NO. 数据表或图纸\n文件号')
    ws.cell(4, col+1, 'DWG-332')
    ws.cell(1, col+2, 'ITEM NO. 物料编码')
    ws.cell(4, col+2, 'ITEM-123')
    ws.cell(4, 1, 'ST-101')
    ws.cell(4, 2, 'PID-001')
    path = tmp_path / 'equipment.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    f = result['关联明细'][0]['字段']
    assert f['型号'] == 'MODEL-A'
    assert f['厂家名称'] == 'Supplier A'
    assert f['操作压力'] == 0
    assert f['操作温度'] == 134
    assert f.get('设计压力') == (0.7 if with_design else None)
    assert f.get('设计温度') == (170 if with_design else None)
    assert f['DATA SHEET OR DWG. NO. 数据表或图纸文件号'] == 'DWG-332'
    assert result['型号'] is None
    from src.equipment_list_writer import DEFAULT_MAPPING, load_mapping, resolve_value_with_source

    rules = load_mapping(DEFAULT_MAPPING)['columns']
    context = {'detail': result['关联明细'][0], 'public': {}, 'source_file': path.name}
    mapped = [resolve_value_with_source(rules[str(c)], context, 1, c)[0] for c in range(10, 19)]
    assert mapped == ['TC', 'BPE', 'DN25', 0, 134,
                      0.7 if with_design else None, 170 if with_design else None, 'Supplier A', 'MODEL-A']


def test_unmerged_blank_column_does_not_inherit_header(tmp_path):
    book = Workbook()
    ws = book.active
    ws.append(['Tag No. 位号', 'PID号', '型号', None, '备注'])
    ws.append(['ST-101', 'PID-001', 'MODEL-A', 'not-a-model', 'Material inspection'])
    path = tmp_path / 'single.xlsx'
    book.save(path)
    f = parse_valve_workbook(path)['关联明细'][0]['字段']
    assert f['型号'] == 'MODEL-A'
    assert f['备注'] == 'Material inspection'


@pytest.mark.parametrize('sheet_name', ['清单', 'List中英文'])
@pytest.mark.parametrize('reverse', [False, True])
def test_parameter_json_to_equipment_workbook(tmp_path, sheet_name, reverse):
    from openpyxl import load_workbook
    from src.equipment_list_writer import write_equipment_list_from_extractions

    source = tmp_path / 'parameter.xlsx'
    parameter_workbook(source, reverse)
    source_book = load_workbook(source)
    source_book.active.title = sheet_name
    source_book.save(source)
    structured = parse_valve_workbook(source)
    extracted = {'关联明细': structured['关联明细'], '公共参数': {}, 'source_file': source.name}
    json_path = tmp_path / 'parameter_extracted.json'
    json_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding='utf-8')
    extracted = json.loads(json_path.read_text(encoding='utf-8'))
    fields = extracted['关联明细'][0]['字段']
    assert fields['尺寸'] == 'DN25'
    assert fields['标准'] == 'ASME BPE'
    assert fields['材质'] == '316L'
    assert '形式' not in fields
    template = tmp_path / 'template.xlsx'
    book = Workbook()
    book.active.append(['Equipment List'])
    book.save(template)
    before = template.read_bytes()
    output = tmp_path / 'filled.xlsx'
    summary = write_equipment_list_from_extractions([(source, extracted)], template, output)
    ws = load_workbook(output).active
    assert [ws.cell(4, c).value for c in range(10, 19)] == [
        None, 'ASME BPE', 'DN25', '0.3', '134', None, None, None, None,
    ]
    assert ws.cell(4, 2).value == 'ST-101'
    assert ws.cell(4, 5).value == '316L'
    assert ws.cell(4, 9).value == 'PID-001'
    assert ws.max_row == 4
    assert summary.written_rows == 1
    assert summary.report_path.exists()
    assert template.read_bytes() == before


def test_unit_without_value_does_not_fill_pressure(tmp_path):
    from openpyxl import load_workbook

    path = tmp_path / 'empty_pressure.xlsx'
    parameter_workbook(path)
    book = load_workbook(path)
    ws = book.active
    for cell in ws[5]:
        if cell.value == 'Pressure 压力':
            ws.cell(7, cell.column).value = None
    book.save(path)
    f = parse_valve_workbook(path)['关联明细'][0]['字段']
    assert '操作压力' not in f


def test_connection_type_right_value_is_used_when_list_has_no_valid_style(tmp_path):
    book = Workbook()
    cover = book.active
    cover.title = 'Data Sheet'
    cover['A1'] = 'Connection Type 连接类型'
    cover['B1'] = 'Butt Weld'

    list_sheet = book.create_sheet('清单')
    list_sheet.append(['Tag No. 位号', 'PID No. PID号', 'Name 名称'])
    list_sheet.append(['BV-101', 'PP-001', 'Block Valve'])

    source = tmp_path / 'connection-fallback.xlsx'
    book.save(source)

    result = parse_valve_workbook(source)
    assert len(result['关联明细']) == 1
    fields = result['关联明细'][0]['字段']
    assert fields['CONNECTION 连接'] == 'Butt Weld'
    assert fields['CONNECTION STYLE 连接型式'] == 'Butt Weld'
    assert fields['形式'] == 'Butt Weld'


def test_invalid_list_connection_type_falls_back_to_other_sheet(tmp_path):
    book = Workbook()
    list_sheet = book.active
    list_sheet.title = 'List中英文'
    list_sheet.append(['Tag No. 位号', 'PID No. PID号', 'Connection Type 连接类型'])
    list_sheet.append(['BV-102', 'PP-002', 'N/A'])

    datasheet = book.create_sheet('阀门数据')
    datasheet['A1'] = 'Connection Type 连接类型'
    datasheet['B1'] = 'Threaded'

    source = tmp_path / 'connection-invalid-list.xlsx'
    book.save(source)

    fields = parse_valve_workbook(source)['关联明细'][0]['字段']
    assert fields['CONNECTION 连接'] == 'Threaded'


@pytest.mark.parametrize('start_row', [4, 5, 9])
@pytest.mark.parametrize('header_depth', [3, 4])
def test_shifted_upstream_headers_do_not_use_outlet_backpressure(tmp_path, start_row, header_depth):
    from src.equipment_list_writer import DEFAULT_MAPPING, load_mapping, resolve_value_with_source

    book = Workbook()
    ws = book.active
    ws.title = 'List中英文'
    ws['A1'] = 'PARAMETER LIST 参数表'
    ws['B2'] = '2025-01-21'
    end_row = start_row + header_depth - 1
    for col, label in [(1, 'Tag No. 位号'), (2, 'PID No. PID号'),
                       (3, 'Upsteam Fluid 入口介质'), (10, 'Remark 备注')]:
        ws.cell(start_row, col, label)
        ws.merge_cells(start_row=start_row, end_row=end_row, start_column=col, end_column=col)
    ws.cell(start_row, 4, 'Upstream 入口')
    ws.merge_cells(start_row=start_row, end_row=start_row, start_column=4, end_column=7)
    for col, label in [(4, 'Pressure 操作压力'), (6, 'Temp.操作温度'), (8, 'Downstream Backpressure 出口背压')]:
        row = start_row if col == 8 else start_row + 1
        ws.cell(row, col, label)
        ws.merge_cells(start_row=row, end_row=end_row-1, start_column=col, end_column=col+1)
        ws.cell(end_row, col, 'Value值')
        ws.cell(end_row, col+1, 'Unit单位')
    for i, value in enumerate(['ST-101', 'PID-001', 'PS', 3, 'bar(g)', 134, '°C', 0.8, 'bar(g)', 'Pressure inspection'], 1):
        ws.cell(end_row+1, i, value)
    for i, value in enumerate(['ST-102', 'PID-002', 'PS', None, 'bar(g)', 100, '°C', 0.6, 'bar(g)', 'second'], 1):
        ws.cell(end_row+2, i, value)
    path = tmp_path / 'upstream.xlsx'
    book.save(path)
    result = parse_valve_workbook(path)
    assert len(result['关联明细']) == 2
    first, second = result['关联明细']
    assert first['字段']['操作压力'] == '0.3'
    assert first['字段']['操作温度'] == '134'
    assert first['字段']['Fluid 介质'] == 'PS'
    assert first['字段']['Downstream Backpressure 出口背压 Value值'] == '0.08'
    assert '操作压力' not in second['字段']
    rules = load_mapping(DEFAULT_MAPPING)['columns']
    for detail, pressure in [(first, '0.3'), (second, None)]:
        context = {'detail': detail, 'public': {}, 'source_file': path.name}
        assert resolve_value_with_source(rules['13'], context, 1, 13)[0] == pressure
        assert resolve_value_with_source(rules['15'], context, 1, 15)[0] is None
