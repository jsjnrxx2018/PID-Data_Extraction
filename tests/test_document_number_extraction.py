from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from src import valve_parser
from src.equipment_list_writer import (
    DEFAULT_MAPPING, load_mapping, resolve_value_with_source,
    write_equipment_list_from_extractions,
)


@pytest.mark.parametrize('label', ['Document No.文件编号', 'Document No.\n文件编号', 'Document Number 文件编号'])
def test_cover_number_beats_cutsheet_reference(label):
    cells = [
        valve_parser.Cell('Frontpage', 45, 26, label),
        valve_parser.Cell('Frontpage', 46, 26, 'PP26-0086-T-000014'),
        valve_parser.Cell('DataSheet1数据表', 50, 20, 'Cutsheet Document Number'),
        valve_parser.Cell('DataSheet1数据表', 50, 30, 'VENDOR-123', column_span=1),
        valve_parser.Cell('DataSheet1数据表', 51, 20, 'item code'),
        valve_parser.Cell('DataSheet1数据表', 51, 30, 526489),
    ]
    # The cutsheet field is also valid; the cover must win independently of validation.
    cells[2] = valve_parser.Cell('DataSheet1数据表', 50, 20, 'Cutsheet Document Number', column_span=10)
    assert valve_parser._find_field('文件编号', cells)[0] == 'PP26-0086-T-000014'


@pytest.mark.parametrize('header', ['item code', 'Item Code 物料编码', '物料编码', 'Rev.', 'Document Type文件类型'])
def test_number_does_not_consume_next_field(header):
    cells = [valve_parser.Cell('DataSheet', 0, 0, 'Cutsheet Document Number'),
             valve_parser.Cell('DataSheet', 1, 0, header),
             valve_parser.Cell('DataSheet', 1, 1, 526489)]
    assert valve_parser._find_field('文件编号', cells)[0] is None


def test_number_does_not_jump_across_blank_rows_or_columns():
    cells = [valve_parser.Cell('Frontpage', 0, 0, 'Document No.'),
             valve_parser.Cell('Frontpage', 4, 0, 'OTHER-123'),
             valve_parser.Cell('Frontpage', 0, 5, 'REV-02')]
    assert valve_parser._find_field('文件编号', cells)[0] is None


@pytest.mark.parametrize('vertical', [True, False])
def test_merged_number_label_accepts_adjacent_value(vertical):
    cells = [valve_parser.Cell('Cover', 0, 0, 'Document No.', row_span=2, column_span=4),
             valve_parser.Cell('Cover', 2 if vertical else 0, 0 if vertical else 4, 'CUSTOM-DWG-17')]
    assert valve_parser._find_field('文件编号', cells)[0] == 'CUSTOM-DWG-17'


def test_cover_is_preferred_over_other_exact_labels_and_client_number():
    cells = []
    for sheet, label, value in [('AAA', 'Document No.', 'VENDOR-123'),
                              ('Frontpage', 'Document No.文件编号', 'PROJECT-456'),
                              ('Frontpage', 'Client Document No.客户文件编号', 'CLIENT-789')]:
        row = len(cells)
        cells.extend([valve_parser.Cell(sheet, row, 0, label),
                      valve_parser.Cell(sheet, row+1, 0, value)])
    assert valve_parser._find_field('文件编号', cells)[0] == 'PROJECT-456'


@pytest.mark.parametrize('path', ['public', 'detail'])
def test_old_json_header_falls_back_to_filename(path):
    context = {'source_file': 'PP26-0086-T-000014_valve.xls',
               'public': {'文件编号': 'item code'}, 'detail': {'字段': {}}}
    if path == 'detail':
        context['detail']['字段']['DATA SHEET OR DWG. NO. 数据表或图纸文件号'] = 'Item Code 物料编码'
    rule = load_mapping(DEFAULT_MAPPING)['columns']['19']
    assert resolve_value_with_source(rule, context, 1, 19) == ('PP26-0086-T-000014', 'source_document_number')


def test_workbook_json_and_summary_number(tmp_path: Path):
    source = tmp_path / 'PP26-0086-T-000014_valve.xlsx'
    book = Workbook()
    cover = book.active
    cover.title = 'Frontpage'
    cover['AA46'] = 'Document No.文件编号'
    cover['AA47'] = 'PP26-0086-T-000014'
    sheet = book.create_sheet('DataSheet1数据表')
    sheet['U51'] = 'Cutsheet Document Number'
    sheet['U52'] = 'item code'
    sheet['AE52'] = 526489
    detail = book.create_sheet('清单')
    detail.append(['Tag No.', 'PID No.'])
    detail.append(['RFPU-PRV001', 'PP26-0086-T-000001'])
    detail.append(['RFPU-PRV002', 'PP26-0086-T-000001'])
    book.save(source)
    parsed = valve_parser.parse_valve_workbook(source)
    assert parsed['文件编号'] == 'PP26-0086-T-000014'
    data = {'公共参数': parsed, '关联明细': parsed['关联明细']}
    template, output = tmp_path / 'template.xlsx', tmp_path / 'result.xlsx'
    Workbook().save(template)
    write_equipment_list_from_extractions([(source, data)], template, output)
    result = load_workbook(output)
    assert [result.active.cell(row, 19).value for row in (4, 5)] == ['PP26-0086-T-000014'] * 2
    result.close()
