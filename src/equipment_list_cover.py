"""Load the XLS cover through LibreOffice, retaining layout and images."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import subprocess
import tempfile
import shutil
from threading import Lock

COVER_PATH = Path(__file__).resolve().parent.parent / 'rules' / 'Equipment List封面页.xls'
_conversion_lock = Lock()

@lru_cache(maxsize=2)
def _converted_cover(path, modified, size):
    executable = shutil.which('libreoffice') or shutil.which('soffice')
    if not executable:
        raise RuntimeError('LibreOffice is required to load the Equipment List cover template')
    with _conversion_lock, tempfile.TemporaryDirectory(prefix='equipment-cover-') as directory:
        folder = Path(directory)
        source = folder / 'cover.xls'
        shutil.copyfile(path, source)
        result = subprocess.run(
            [executable, '-env:UserInstallation=' + (folder / 'profile').as_uri(),
             '--headless', '--convert-to', 'xlsx', '--outdir', str(folder), str(source)],
            capture_output=True, text=True, timeout=90,
        )
        converted = folder / 'cover.xlsx'
        if result.returncode or not converted.exists():
            raise RuntimeError('Failed to convert Equipment List cover: ' + result.stderr[-1000:])
        return converted.read_bytes()

def normalize_footer_line_breaks(path):
    """Write footer line breaks in a form Excel, WPS and LibreOffice accept."""
    import re
    import zipfile
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.footer.tmp')
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, 'w') as target:
            for entry in source.infolist():
                data = source.read(entry.filename)
                if entry.filename.startswith('xl/worksheets/') and entry.filename.endswith('.xml'):
                    data = re.sub(
                        rb'(<oddFooter>)(.*?)(</oddFooter>)',
                        lambda match: match[1] + match[2].replace(b'_x000a_', b'&#10;') + match[3],
                        data, flags=re.S,
                    )
                target.writestr(entry, data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def create_workbook_with_cover():
    from openpyxl import load_workbook
    stat = COVER_PATH.stat()
    data = _converted_cover(str(COVER_PATH), stat.st_mtime_ns, stat.st_size)
    workbook = load_workbook(BytesIO(data))
    cover = workbook.worksheets[0]
    for other in list(workbook.worksheets[1:]):
        workbook.remove(other)
    cover.title = 'Equipment List封面页'
    cover.sheet_state = 'visible'
    cover.print_area = 'A1:AQ49'
    cover.sheet_view.view = 'pageBreakPreview'
    cover.sheet_view.showGridLines = True
    cover.sheet_view.zoomScale = 85
    cover.sheet_view.topLeftCell = 'A1' 
    cover.sheet_properties.pageSetUpPr.fitToPage = True
    cover.page_setup.fitToWidth = 1
    cover.page_setup.fitToHeight = 1
    workbook.active = 0
    return workbook


def configure_print_and_fill_pages(workbook):
    """Count summary pages using the server print engine, excluding the cover."""
    import re
    from openpyxl import load_workbook
    summary = workbook['Equipment List']
    for sheet in workbook.worksheets:
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A3 if sheet == summary else sheet.PAPERSIZE_A4
        sheet.page_setup.orientation = sheet.ORIENTATION_LANDSCAPE if sheet == summary else sheet.ORIENTATION_PORTRAIT
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1 if sheet != summary else 0
        sheet.page_setup.scale = None
        if sheet == summary:
            sheet.print_area = sheet.calculate_dimension()
    # U is now the last column; the legacy template had no outside border there.
    from copy import copy
    from openpyxl.styles import Side
    for row in range(1, summary.max_row + 1):
        cell = summary.cell(row, 21)
        border = copy(cell.border)
        border.right = Side(style='thin', color='000000')
        cell.border = border
    summary.sheet_view.showGridLines = False
    summary.print_title_rows = '1:3'
    # Summary numbering continues after the single-page cover.
    summary.page_setup.firstPageNumber = 2
    summary.page_setup.useFirstPageNumber = True
    summary.HeaderFooter.differentOddEven = False
    summary.HeaderFooter.differentFirst = False
    summary.oddFooter.left.text = 'Doc NO:\nDoc Name: Equipment List'
    summary.oddFooter.right.text = 'Rev:\nPage &P of &N'
    for footer in (summary.oddFooter.left, summary.oddFooter.right):
        footer.font = 'Arial'
        footer.size = 8
        footer.color = '000000'
    summary.page_margins.footer = 0.2
    summary.page_margins.bottom = max(summary.page_margins.bottom or 0, 0.5)
    executable = shutil.which('libreoffice') or shutil.which('soffice')
    pdfinfo = shutil.which('pdfinfo')
    if not executable or not pdfinfo:
        raise RuntimeError('LibreOffice and pdfinfo are required to calculate summary print pages')
    # openpyxl closes image streams during save; reset them for the final save.
    images = [(image, image._data()) for sheet in workbook for image in sheet._images]
    for image, data in images:
        image.ref = BytesIO(data)
    buffer = BytesIO()
    workbook.save(buffer)
    for image, data in images:
        image.ref = BytesIO(data)
    printing = load_workbook(BytesIO(buffer.getvalue()))
    for sheet in list(printing.worksheets):
        if sheet.title != 'Equipment List':
            printing.remove(sheet)
    printing.active = 0
    with tempfile.TemporaryDirectory(prefix='equipment-pages-') as directory:
        folder = Path(directory)
        source = folder / 'summary.xlsx'
        printing.save(source)
        normalize_footer_line_breaks(source)
        # Freeze the print engine's computed wrapped row heights in the delivered
        # workbook so clients do not independently auto-fit into different pages.
        layout_folder = folder / 'layout'
        layout_folder.mkdir()
        layout_process = subprocess.run(
            [executable, '-env:UserInstallation=' + (folder / 'layout-profile').as_uri(),
             '--headless', '--convert-to', 'xlsx', '--outdir', str(layout_folder), str(source)],
            capture_output=True, text=True, timeout=120,
        )
        layout_path = layout_folder / 'summary.xlsx'
        if layout_process.returncode or not layout_path.exists():
            raise RuntimeError('Failed to determine summary row heights: ' + layout_process.stderr[-1000:])
        layout = load_workbook(layout_path)
        layout_sheet = layout['Equipment List']
        for row in range(1, summary.max_row + 1):
            height = layout_sheet.row_dimensions[row].height or layout_sheet.sheet_format.defaultRowHeight
            summary.row_dimensions[row].height = height
            printing['Equipment List'].row_dimensions[row].height = height
        layout.close()
        printing.save(source)
        normalize_footer_line_breaks(source)
        process = subprocess.run(
            [executable, '-env:UserInstallation=' + (folder / 'profile').as_uri(),
             '--headless', '--convert-to', 'pdf', '--outdir', str(folder), str(source)],
            capture_output=True, text=True, timeout=120,
        )
        pdf = folder / 'summary.pdf'
        if process.returncode or not pdf.exists():
            raise RuntimeError('Failed to calculate summary print pages: ' + process.stderr[-1000:])
        info = subprocess.run([pdfinfo, str(pdf)], capture_output=True, text=True, timeout=15)
        match = re.search(r'^Pages:\s*(\d+)\s*$', info.stdout, re.M)
        if info.returncode or not match:
            raise RuntimeError('Unable to read summary PDF page count')
        pages = int(match.group(1))
    # Persist the measured page grid so WPS cannot add an automatic sixth page.
    summary.page_setup.fitToHeight = pages
    summary.oddFooter.right.text = f'Rev:\nPage &P of {pages + 1}'
    cover = workbook['Equipment List封面页']
    for row in cover:
        for cell in row:
            label = re.sub(r'\s+', '', str(cell.value or '')).casefold()
            if label in {'pages页数', '页数', 'pages'}:
                target = cover.cell(cell.row + 1, cell.column)
                target.value = pages + 1  # Include the single-page cover.
                target.alignment = target.alignment.copy(wrap_text=True)
                workbook.active = 0
                return pages
    raise RuntimeError('Pages field not found in Equipment List cover template')


def restore_cover_textboxes(output_path):
    """Restore XLS-converted text drawings that openpyxl cannot round-trip."""
    normalize_footer_line_breaks(output_path)
    import zipfile
    import xml.etree.ElementTree as ET
    import posixpath
    from copy import deepcopy
    import os
    stat = COVER_PATH.stat()
    original = _converted_cover(str(COVER_PATH), stat.st_mtime_ns, stat.st_size)
    ns = {'xdr': 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
          'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
    shapes = []
    with zipfile.ZipFile(BytesIO(original)) as source:
        for name in source.namelist():
            if name.startswith('xl/drawings/') and name.endswith('.xml'):
                for anchor in ET.fromstring(source.read(name)):
                    if anchor.find('xdr:sp', ns) is not None and anchor.findall('.//a:t', ns):
                        shapes.append(deepcopy(anchor))
    if not shapes:
        return
    with zipfile.ZipFile(output_path) as source:
        rels = ET.fromstring(source.read('xl/worksheets/_rels/sheet1.xml.rels'))
        target = next(r.attrib['Target'] for r in rels if r.attrib.get('Type', '').endswith('/drawing'))
        name = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl/worksheets', target))
        drawing = ET.fromstring(source.read(name))
        ids = [int(node.attrib['id']) for node in drawing.findall('.//xdr:cNvPr', ns)]
        next_id = max(ids, default=0) + 1
        for anchor in shapes:
            for node in anchor.findall('.//xdr:cNvPr', ns):
                node.set('id', str(next_id))
                next_id += 1
            drawing.append(anchor)
        replacement = ET.tostring(drawing, encoding='utf-8', xml_declaration=True)
        with tempfile.NamedTemporaryFile(dir=Path(output_path).parent, suffix='.xlsx', delete=False) as temporary:
            temp_path = Path(temporary.name)
        try:
            with zipfile.ZipFile(temp_path, 'w') as destination:
                for item in source.infolist():
                    destination.writestr(item, replacement if item.filename == name else source.read(item.filename))
            # Source zip closes below, then atomically replace the final workbook.
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
    os.replace(temp_path, output_path)
