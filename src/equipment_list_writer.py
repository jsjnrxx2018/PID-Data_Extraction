"""Build a filled Equipment List workbook from extracted Excel JSON."""

from __future__ import annotations

import argparse
from copy import copy
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from src.brand_normalizer import standardize_brand_name  # noqa: E402
from src.extraction_validation import (
    clean_upload_name,
    document_number_from_name,
    invalid_metadata,
    is_missing_measurement,
    normalize_pressure_fields,
    normalize_pressure_value,
    normalize_temperature_value,
    unit_kind,
)

EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm"}
DEFAULT_SOURCE_DIR = ROOT / "test_data_cleared"
DEFAULT_TEMPLATE = ROOT / "templates" / "Equipment_List.xls"
DEFAULT_OUTPUT = ROOT / "outputs" / "Equipment_List_filled.xlsx"
DEFAULT_MAPPING = ROOT / "rules" / "equipment-list-mapping.json"
HEADER_ROWS = 3
DEFAULT_MAX_COLUMNS = 21
DETAIL_ROWS_KEY = "\u5173\u8054\u660e\u7ec6"
PUBLIC_FIELDS_KEY = "\u516c\u5171\u53c2\u6570"
FIELD_GROUP_KEY = "\u5b57\u6bb5"
SOURCE_FILE_KEY = "source_file"
UPLOAD_PREFIX_RE = re.compile(r"^\d{3,}_(.+)$")


@dataclass(frozen=True)
class TemplateSheet:
    title: str
    values: list[list[Any]]
    merged_ranges: list[tuple[int, int, int, int]]
    column_widths: dict[int, float]
    row_heights: dict[int, float]
    borders: dict[tuple[int, int], Border]


@dataclass(frozen=True)
class WriteSummary:
    output: Path
    report_path: Path
    report: dict[str, Any]
    processed_files: int
    source_files: int
    written_rows: int


def workbook_paths(source_dir: Path) -> list[Path]:
    return sorted(path for path in source_dir.iterdir() if path.suffix.lower() in EXCEL_SUFFIXES)


def load_mapping(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def strip_removed_equipment_fields(value: Any) -> Any:
    """Exclude retired Equipment List fields and their raw header aliases."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            label = re.sub(r"[^a-z0-9\u3400-\u9fff]", "", str(key).casefold())
            if (any(part in label for part in ("模型状态", "管道等级", "管线号", "图块名", "modelcond", "pipeclass", "pipename", "blockname"))
                    or label == "handle" or label.startswith("locationequipmentorpipe")
                    or "设备管道号" in label):
                continue
            result[key] = strip_removed_equipment_fields(item)
        return result
    if isinstance(value, list):
        return [strip_removed_equipment_fields(item) for item in value]
    return value


def ensure_equipment_detail_fields(extracted: dict[str, Any]) -> dict[str, Any]:
    """Make every Equipment List source key explicit in extracted JSON.

    Parsers should preserve source fields, but a workbook that has no column
    for a business field used to omit that key entirely.  Consumers then had
    to distinguish "not found" from a parser version that never knew the
    field.  The mapping file is the single schema source: every
    ``detail.字段.*`` source is added with ``None`` when absent, so the
    serialized JSON uses the unambiguous JSON ``null`` value.
    """
    mapping = load_mapping(DEFAULT_MAPPING)
    columns = mapping.get("columns", {})
    required_fields: list[str] = []
    for rule in columns.values():
        for source in [*normalize_sources(rule), *[str(item) for item in rule.get("append_sources", [])]]:
            prefix = "detail.字段."
            if source.startswith(prefix):
                field = source.removeprefix(prefix)
                if field and field not in required_fields:
                    required_fields.append(field)

    for detail in extracted.get(DETAIL_ROWS_KEY) or []:
        fields = strip_removed_equipment_fields(detail.setdefault(FIELD_GROUP_KEY, {}))
        detail[FIELD_GROUP_KEY] = fields
        # Older extraction results may preserve the source label instead of
        # the canonical Equipment List field.  Promote those aliases before
        # the mapping is resolved, so Item No./标准码 behave as fallbacks in
        # every entry point, not only when the workbook is parsed again.
        canonical = "ITEM NO. 物料编码"
        if not _is_valid_material_number(fields.get(canonical)):
            fields[canonical] = None
            for alias in (
                "物料编码",
                "标准码",
                "标准号",
                "标准编号",
                "Item No.",
                "Item No. 标准码",
                "Standard Code",
                "Standard No.",
                "Standard Number",
            ):
                value = fields.get(alias)
                if value not in (None, "") and not invalid_metadata(value):
                    fields[canonical] = value
                    break
        for field in required_fields:
            fields.setdefault(field, None)
    return extracted


def default_report_path(output_path: Path) -> Path:
    return output_path.with_suffix(".report.json")


def load_template(path: Path) -> TemplateSheet:
    if path.suffix.lower() == ".xls":
        return load_xls_template(path)
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        return load_xlsx_template(path)
    raise ValueError(f"Unsupported template suffix: {path.suffix}")


def load_xls_template(path: Path) -> TemplateSheet:
    import xlrd

    book = xlrd.open_workbook(str(path), formatting_info=True)
    sheet = book.sheet_by_index(0)
    max_columns = max(DEFAULT_MAX_COLUMNS, sheet.ncols)
    values = [
        [sheet.cell_value(row, column) if row < sheet.nrows and column < sheet.ncols else None for column in range(max_columns)]
        for row in range(HEADER_ROWS)
    ]
    merged_ranges = [
        (row_low + 1, row_high, col_low + 1, col_high)
        for row_low, row_high, col_low, col_high in sheet.merged_cells
        if row_low < HEADER_ROWS
    ]
    column_widths = {
        column + 1: max(info.width / 256, 8)
        for column, info in sheet.colinfo_map.items()
        if column < max_columns
    }
    row_heights = {
        row + 1: info.height / 20
        for row, info in sheet.rowinfo_map.items()
        if row < HEADER_ROWS and info.height
    }
    borders = {
        (row + 1, column + 1): _convert_xls_border(book, sheet.cell_xf_index(row, column))
        for row in range(min(HEADER_ROWS, sheet.nrows))
        for column in range(min(max_columns, sheet.ncols))
    }
    return TemplateSheet(sheet.name, values, merged_ranges, column_widths, row_heights, borders)


def load_xlsx_template(path: Path) -> TemplateSheet:
    from openpyxl import load_workbook

    workbook = load_workbook(path)
    sheet = workbook.worksheets[0]
    max_columns = max(DEFAULT_MAX_COLUMNS, sheet.max_column)
    values = [[sheet.cell(row=row, column=column).value for column in range(1, max_columns + 1)] for row in range(1, HEADER_ROWS + 1)]
    merged_ranges = []
    for merged_range in sheet.merged_cells.ranges:
        min_col, min_row, max_col, max_row = merged_range.bounds
        if min_row <= HEADER_ROWS:
            merged_ranges.append((min_row, max_row, min_col, max_col))
    column_widths = {
        column: sheet.column_dimensions[get_column_letter(column)].width
        for column in range(1, max_columns + 1)
        if sheet.column_dimensions[get_column_letter(column)].width
    }
    row_heights = {row: sheet.row_dimensions[row].height for row in range(1, HEADER_ROWS + 1) if sheet.row_dimensions[row].height}
    borders = {
        (row, column): copy(sheet.cell(row=row, column=column).border)
        for row in range(1, HEADER_ROWS + 1)
        for column in range(1, max_columns + 1)
    }
    return TemplateSheet(sheet.title, values, merged_ranges, column_widths, row_heights, borders)


def _xls_border_style(value: Any) -> str | None:
    styles = {
        0: None, 1: "thin", 2: "medium", 3: "dashed", 4: "dotted",
        5: "thick", 6: "double", 7: "hair", 8: "mediumDashed",
        9: "dashDot", 10: "mediumDashDot", 11: "dashDotDot", 12: "mediumDashDotDot",
        13: "slantDashDot",
    }
    return styles.get(value, "thin" if value else None)


def _convert_xls_border(book: Any, xf_index: int) -> Border:
    border = book.xf_list[xf_index].border

    def side(name: str) -> Side:
        return Side(style=_xls_border_style(getattr(border, f"{name}_line_style", 0)))

    return Border(left=side("left"), right=side("right"), top=side("top"), bottom=side("bottom"))


def create_output_workbook(template: TemplateSheet) -> Workbook:
    from src.equipment_list_cover import create_workbook_with_cover
    workbook = create_workbook_with_cover()
    sheet = workbook.create_sheet("Equipment List")

    thin = Side(style="thin", color="808080")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row_index, row_values in enumerate(template.values, start=1):
        for column_index, value in enumerate(row_values[:DEFAULT_MAX_COLUMNS], start=1):
            cell = sheet.cell(row=row_index, column=column_index)
            cell.value = _rich_text(value, bold=True, chinese_font="宋体")
            cell.font = Font(name="宋体", bold=True, size=8)
            cell.fill = PatternFill()
            cell.border = copy(template.borders.get((row_index, column_index), border))
            cell.alignment = header_alignment

    for start_row, end_row, start_column, end_column in template.merged_ranges:
        if start_row <= HEADER_ROWS and start_column <= DEFAULT_MAX_COLUMNS:
            end_column = min(end_column, DEFAULT_MAX_COLUMNS)
            sheet.merge_cells(start_row=start_row, end_row=end_row, start_column=start_column, end_column=end_column)

    for column in range(1, DEFAULT_MAX_COLUMNS + 1):
        width = template.column_widths.get(column, 14)
        sheet.column_dimensions[get_column_letter(column)].width = width
    for row in range(1, HEADER_ROWS + 1):
        if row in template.row_heights:
            sheet.row_dimensions[row].height = template.row_heights[row]

    sheet.freeze_panes = "A4"
    return workbook


CHINESE_RE = re.compile(r"[\u3400-\u9fff]")


def _text_block(text: str, is_chinese: bool, bold: bool, chinese_font: str) -> TextBlock:
    return TextBlock(
        InlineFont(rFont=chinese_font if is_chinese else "Arial", sz=8, b=bold),
        text,
    )


def _rich_text(value: Any, *, bold: bool, chinese_font: str) -> Any:
    """Apply separate Chinese/English fonts inside mixed-language cells."""
    if value in (None, ""):
        return None
    text = str(value)
    blocks: list[TextBlock] = []
    current: list[str] = []
    current_is_chinese: bool | None = None
    for character in text:
        is_chinese = bool(CHINESE_RE.match(character))
        if current and is_chinese != current_is_chinese:
            blocks.append(_text_block("".join(current), bool(current_is_chinese), bold, chinese_font))
            current = []
        current.append(character)
        current_is_chinese = is_chinese
    if current:
        blocks.append(_text_block("".join(current), bool(current_is_chinese), bold, chinese_font))
    return CellRichText(*blocks)


def get_nested_value(base: Any, parts: list[str]) -> Any:
    value = base
    for part in parts:
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def clean_source_file_name(filename: str | Path | None) -> str:
    if not filename:
        return ""
    name = Path(str(filename)).name
    return clean_upload_name(name)


def clean_source_file_stem(filename: str | Path | None) -> str:
    name = clean_source_file_name(filename)
    return Path(name).stem if name else ""


def normalize_sources(rule: dict[str, Any]) -> list[str]:
    sources = rule.get("sources", rule.get("source", []))
    if isinstance(sources, str):
        return [sources]
    return [str(source) for source in sources or []]


def resolve_source(source: str, context: dict[str, Any], sequence: int) -> Any:
    if source == "equipment_description_mapping":
        from src.equipment_description_mapping import match_equipment_description
        name_rule = load_mapping(DEFAULT_MAPPING)["columns"]["3"]
        name, _ = resolve_value_with_source(name_rule, context, sequence, 3)
        match = match_equipment_description(name)
        context["equipment_description_match"] = match
        return match["description"] if match else None
    if source == "viscosity_kn_fallback":
        fields = (context.get("detail", {}).get(FIELD_GROUP_KEY) or {})
        missing = {"", "n/a", "na", "null", "none", "nan", "-", "--"}
        values = [fields.get("\u7a20\u5ea6\u7cfb\u6570K"), fields.get("\u6d41\u52a8\u6307\u6570n")]
        values = [None if v is None or str(v).strip().casefold() in missing else v for v in values]
        present = [str(v).strip() for v in values if v is not None]
        # Some source lists store both K/n in one cell, e.g. 0.02/1.
        if present and (len(present) == 1 or len(set(present)) == 1):
            number = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
            pair = re.fullmatch(rf"\s*({number})\s*[/\uff0f]\s*({number})\s*", present[0])
            if pair:
                values = list(pair.groups())
        parts = []
        for value, label in zip(values, ("k", "n")):
            if value is None:
                continue
            text = format(value, "g") if isinstance(value, (int, float)) else str(value).strip()
            parts.append(f"{text}({label})")
        return "/".join(parts) or None
    if source == "sequence":
        return sequence
    if source == "source_file_stem":
        source_file = context.get("source_file")
        return clean_source_file_stem(source_file)
    if source == "source_document_number":
        return document_number_from_name(clean_source_file_name(context.get('source_file')))
    if source.startswith("detail."):
        remainder = source.removeprefix("detail.")
        if remainder.startswith(f"{FIELD_GROUP_KEY}."):
            field_name = remainder.removeprefix(f"{FIELD_GROUP_KEY}.")
            return (context.get("detail", {}).get(FIELD_GROUP_KEY) or {}).get(field_name)
        return get_nested_value(context.get("detail"), remainder.split("."))
    if source.startswith("public."):
        return (context.get("public") or {}).get(source.removeprefix("public."))
    return None


INVALID_BY_COLUMN = {
    18: {"\u603b\u6570", "物料编码", "数据表号"},
    19: {"Approved by", "Reviewed by", "Issued by", "QA Review by", "Date", "Signature", "Status"},
}


def is_invalid_column_value(column: int | None, value: Any) -> bool:
    if column is None or value in (None, ""):
        return False
    text = str(value).strip()
    if column in (3, 19) and invalid_metadata(value):
        return True
    if column == 15 and unit_kind(value) in ('temperature', 'mixed'):
        return True
    if column == 16 and unit_kind(value) in ('pressure', 'mixed'):
        return True
    return text in INVALID_BY_COLUMN.get(column, set())


def resolve_value_with_source(rule: dict[str, Any], context: dict[str, Any], sequence: int, column: int | None = None) -> tuple[Any, str | None]:
    if column in (15, 16) and any(issue.get('status') == 'needs_review' for issue in context.get('detail', {}).get('字段校验', [])):
        field = '设计压力' if column == 15 else '设计温度'
        if context['detail'].get('字段', {}).get(field) is None:
            return None, None
    if rule.get("append_sources"):
        base_rule = {key: value for key, value in rule.items() if key != "append_sources"}
        value, source = resolve_value_with_source(base_rule, context, sequence, column)
        parts = [str(value)] if value not in (None, "") else []
        paths = [source] if source else []
        for path in rule["append_sources"]:
            extra = resolve_source(path, context, sequence)
            if extra not in (None, "") and not is_invalid_column_value(column, extra):
                label = path.removeprefix("detail.字段.")
                parts.append(f"{label}: {extra}")
                paths.append(path)
        return ("\n".join(parts), "; ".join(paths)) if parts else (None, None)
    sources = normalize_sources(rule)
    for source in sources or []:
        value = resolve_source(source, context, sequence)
        if value not in (None, "") and not is_invalid_column_value(column, value):
            if column in (13, 15):
                value = normalize_pressure_value(value)
            elif column in (14, 16):
                value = normalize_temperature_value(value)
            return value, source
    if "default" in rule:
        default = rule.get("default")
        if default not in (None, ""):
            if column in (13, 15):
                default = normalize_pressure_value(default)
            elif column in (14, 16):
                default = normalize_temperature_value(default)
            return default, "default"
    candidate = (context.get("detail", {}).get("_model_fallback_columns") or {}).get(str(column))
    if candidate and candidate.get("value") not in (None, "") and not is_invalid_column_value(column, candidate["value"]):
        return candidate["value"], candidate["source"]
    return None, None


def finalize_export_value(value: Any) -> Any:
    """Fill empty exported data only after all extraction/fallback rules finish."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "TBD"
    if isinstance(value, dict):
        return {key: finalize_export_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [finalize_export_value(item) for item in value]
    return value


def resolve_value(sources: Any, context: dict[str, Any], sequence: int, column: int | None = None) -> Any:
    rule = {"sources": sources} if not isinstance(sources, dict) else sources
    value, _ = resolve_value_with_source(rule, context, sequence, column)
    return value



def _clean_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _normalized_material_label(value: Any) -> str:
    return re.sub(r"\s+", " ", _clean_cell(value)).strip(" /：:").casefold()


def _is_material_number_label(value: Any) -> bool:
    """Recognize both Item No. and standard-code labels used by source sheets."""
    text = _normalized_material_label(value)
    if not text or re.search(
        r"设备\s*/?\s*位号|设备位号|tag\s*(?:no\.?|number)|location|"
        r"滤壳|滤芯|housing|element|cartridge|shell",
        text,
        re.I,
    ):
        return False
    return bool(
        re.fullmatch(r"(?:item|material)\s*(?:no\.?|number|code)", text, re.I)
        or re.search(r"物料编码|物料号|料号", text, re.I)
        or re.fullmatch(r"标准\s*(?:码|号|编号)", text, re.I)
        or re.fullmatch(r"standard\s*(?:code|no\.?|number)", text, re.I)
        or re.search(r"(?:item|material)\s*(?:no\.?|number|code)", text, re.I)
    )


def _is_valid_material_number(value: Any) -> bool:
    if value is None or invalid_metadata(value):
        return False
    text = _clean_cell(value)
    if not text or _is_material_number_label(text):
        return False
    if re.search(r"\bremarks?\b|备注", text, re.I):
        return False
    return not bool(re.fullmatch(
        r"(?:rev(?:ision)?\.?|date|document\s*(?:no\.?|number|name)|"
        r"status|value|unit|值|单位|item\s*code)",
        text,
        re.I,
    ))


def _rows_from_workbook(path: Path) -> list[tuple[str, list[list[Any]]]]:
    if path.suffix.lower() == ".xls":
        import xlrd

        book = xlrd.open_workbook(str(path), formatting_info=False)
        return [(sheet.name, [[sheet.cell_value(row, col) for col in range(sheet.ncols)] for row in range(sheet.nrows)]) for sheet in book.sheets()]

    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    return [(sheet.title, [list(row) for row in sheet.iter_rows(values_only=True)]) for sheet in workbook.worksheets]


def _value_below(rows: list[list[Any]], label: str) -> str | None:
    needle = label.lower()
    for row_index, row in enumerate(rows[:-1]):
        for column_index, value in enumerate(row):
            if needle == _clean_cell(value).lower():
                for below in range(row_index + 1, min(row_index + 4, len(rows))):
                    candidate = _clean_cell(rows[below][column_index] if column_index < len(rows[below]) else None)
                    if candidate:
                        return candidate
    return None


def _values_by_label(rows: list[list[Any]], label_parts: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for row in rows:
        for column_index, value in enumerate(row):
            label = _clean_cell(value)
            if not label:
                continue
            normalized = label.lower()
            if all(part.lower() in normalized for part in label_parts):
                for candidate in row[column_index + 1:]:
                    candidate_text = _clean_cell(candidate)
                    if candidate_text:
                        values.append(candidate_text)
                        break
    return values


def _first_value(rows: list[list[Any]], *label_parts: str) -> str | None:
    values = _values_by_label(rows, tuple(label_parts))
    return values[0] if values else None


def _first_material_number(rows: list[list[Any]]) -> str | None:
    """Read the value to the right of an Item No./标准码 label.

    The source workbooks use both labels interchangeably.  Scan the actual
    label cells instead of substring-searching a row, so a later unrelated
    field cannot be mistaken for the material number.  Blank spacer cells are
    allowed because some .xls layouts leave columns between label and value;
    the next metadata label stops the scan.
    """
    for row in rows:
        for column_index, value in enumerate(row):
            if not _is_material_number_label(value):
                continue
            for candidate in row[column_index + 1:]:
                candidate_text = _clean_cell(candidate)
                if not candidate_text:
                    continue
                if _is_valid_material_number(candidate_text):
                    return candidate_text
                if _is_material_number_label(candidate_text) or invalid_metadata(candidate_text):
                    break
    return None


def _is_valid_connection_type(value: Any) -> bool:
    text = _clean_cell(value)
    if not text or re.fullmatch(r"n\s*/?\s*a|[-–—]+", text, re.I):
        return False
    return not bool(re.fullmatch(
        r"(?:connection(?:\s+(?:type|style|standard|size))?|连接(?:类型|形式|标准|尺寸)|"
        r"style|standard|size|形式|标准|尺寸|value|unit|值|单位)",
        text,
        re.I,
    ))


def _first_connection_type(rows: list[list[Any]]) -> str | None:
    """Read Connection Type's first valid right-hand value for legacy fallback."""
    for row in rows:
        for column_index, value in enumerate(row):
            label = re.sub(r"\s+", " ", _clean_cell(value)).casefold()
            if not (
                re.fullmatch(r"connection type(?:\s+连接类型)?", label)
                or re.fullmatch(r"连接类型(?:\s+connection type)?", label)
            ):
                continue
            for candidate in row[column_index + 1:]:
                if _is_valid_connection_type(candidate):
                    return _clean_cell(candidate)
    return None


def _longest_value(rows: list[list[Any]], *label_parts: str) -> str | None:
    values = [value for value in _values_by_label(rows, tuple(label_parts)) if value.upper() != "N/A"]
    return max(values, key=len) if values else None


def _datasheet_title(rows: list[list[Any]]) -> str | None:
    for row in rows[:5]:
        for value in row[:3]:
            text = _clean_cell(value)
            if text.startswith("DATASHEET"):
                parts = [part.strip() for part in text.splitlines() if part.strip()]
                return parts[-1] if len(parts) > 1 else text
    return None


def _combine_size(inlet: str | None, outlet: str | None) -> str | None:
    if inlet and outlet and inlet != outlet:
        return f"{inlet} / {outlet}"
    return inlet or outlet


def extract_datasheet_detail(path: Path) -> tuple[dict[str, Any], dict[str, Any]] | None:
    try:
        sheets = _rows_from_workbook(path)
    except Exception:
        return None

    all_rows = [row for _, rows in sheets for row in rows]
    data_rows = []
    for _, rows in sheets:
        if any("DATASHEET" in _clean_cell(cell).upper() for row in rows[:5] for cell in row[:3]):
            data_rows = rows
            break
    if not data_rows:
        return None

    document_no = _value_below(all_rows, "Document No.")
    document_name = _value_below(all_rows, "Document Name")
    title = _datasheet_title(data_rows)
    design_temperature = normalize_temperature_value(_first_value(data_rows, "Design Temperature"))
    design_pressure = normalize_pressure_value(_first_value(data_rows, "Design Pressure"))
    connection_type = _first_connection_type(all_rows) or _first_connection_type(data_rows) or _first_value(data_rows, "Connection Type")
    connection_standard = _first_value(data_rows, "Connection Standard")
    connection_size = _combine_size(_first_value(data_rows, "Inlet Size"), _first_value(data_rows, "Outlet Size"))
    material = _first_value(data_rows, "Body")
    supplier = _first_value(data_rows, "Manufacturer", "???") or _longest_value(data_rows, "Manufacturer")
    supplier = standardize_brand_name(supplier)
    model = _longest_value(data_rows, "Model Number")
    item_no = _first_material_number(data_rows)

    fields = {
        "EQUIPMENT NAME \u8bbe\u5907\u540d\u79f0": document_name or title,
        "EQUIPMENT DESCRIPTION \u8bbe\u5907\u63cf\u8ff0": document_name,
        "MATERIAL \u6750\u8d28": material,
        "CONNECTION STYLE \u8fde\u63a5\u578b\u5f0f": connection_type,
        "CONNECTION STANDARD \u8fde\u63a5\u6807\u51c6": connection_standard,
        "CONNECTION SIZE \u7ba1\u9053\u8fde\u63a5\u5c3a\u5bf8": connection_size,
        "\u8bbe\u8ba1\u538b\u529b": design_pressure,
        "\u8bbe\u8ba1\u6e29\u5ea6": design_temperature,
        "\u5382\u5bb6\u540d\u79f0": supplier,
        "Model Number \u578b\u53f7": model,
        "DATA SHEET OR DWG. NO. \u6570\u636e\u8868\u6216\u56fe\u7eb8\u6587\u4ef6\u53f7": document_no,
        "ITEM NO. \u7269\u6599\u7f16\u7801": item_no,
    }
    normalize_pressure_fields(fields)
    for key, value in list(fields.items()):
        if re.search(r"temp|temperature|温度", key, re.I):
            fields[key] = normalize_temperature_value(value)
    fields = {key: value for key, value in fields.items() if value not in (None, "")}
    if not fields:
        return None

    public = {
        "\u8bbe\u8ba1\u538b\u529b": design_pressure,
        "\u8bbe\u8ba1\u6e29\u5ea6": design_temperature,
        "\u4f9b\u5e94\u5546": supplier,
        "\u578b\u53f7": model,
        "\u6587\u4ef6\u7f16\u53f7": document_no,
    }
    public = {key: value for key, value in public.items() if value not in (None, "")}
    detail = {
        "\u5e8f\u53f7": None,
        "\u4f4d\u53f7": None,
        "PID\u53f7": None,
        FIELD_GROUP_KEY: fields,
    }
    extracted = {
        DETAIL_ROWS_KEY: [detail],
        PUBLIC_FIELDS_KEY: public,
        SOURCE_FILE_KEY: path.name,
        "record_count": 0,
        "records": [],
    }
    return extracted, detail


def extract_details_for_path(path: Path, *, extract_workbook=None) -> tuple[list[tuple[Path, dict[str, Any], dict[str, Any]]], str | None]:
    from src import server

    try:
        extracted = (extract_workbook or server.extract_excel)(path)
    except Exception as error:
        fallback = extract_datasheet_detail(path)
        if fallback is None:
            return [], str(error)
        extracted, detail = fallback
        return [(path, extracted, detail)], None

    details = extracted.get(DETAIL_ROWS_KEY) or []
    if not details:
        fallback = extract_datasheet_detail(path)
        if fallback is not None:
            extracted, detail = fallback
            return [(path, extracted, detail)], None
        return [], None
    return [(path, extracted, detail) for detail in details], None


def has_valid_equipment_identifier(value: Any) -> bool:
    return not is_missing_measurement(value)


def is_deleted_source_file(path: Path) -> bool:
    return "--删除" in Path(path).name


def collect_extracted_details_from_paths(
    paths: Iterable[Path],
    *,
    extract_workbook=None,
) -> tuple[list[Path], list[tuple[Path, dict[str, Any], dict[str, Any]]], list[dict[str, str]], list[dict[str, str]]]:
    excel_paths = sorted((Path(path) for path in paths if Path(path).suffix.lower() in EXCEL_SUFFIXES), key=lambda item: item.name)
    detail_rows: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    failed_files: list[dict[str, str]] = []
    excluded_files: list[dict[str, str]] = []
    for path in excel_paths:
        if is_deleted_source_file(path):
            excluded_files.append({
                "source_file": clean_source_file_name(path.name),
                "path": str(path),
                "reason": "文件名标记为删除",
            })
            continue
        if extract_workbook is None:
            rows, error = extract_details_for_path(path)
        else:
            rows, error = extract_details_for_path(path, extract_workbook=extract_workbook)
        if error:
            failed_files.append({"source_file": clean_source_file_name(path.name), "path": str(path), "error": error})
        detail_rows.extend(rows)
    processed_paths = [path for path in excel_paths if not is_deleted_source_file(path)]
    return processed_paths, detail_rows, failed_files, excluded_files


def iter_extracted_details_from_paths(paths: Iterable[Path]) -> Iterable[tuple[Path, dict[str, Any], dict[str, Any]]]:
    _, detail_rows, _, _ = collect_extracted_details_from_paths(paths)
    yield from detail_rows


def iter_extracted_details(source_dir: Path) -> Iterable[tuple[Path, dict[str, Any], dict[str, Any]]]:
    yield from iter_extracted_details_from_paths(workbook_paths(source_dir))


def _write_equipment_list_from_details(
    detail_rows: Iterable[tuple[Path, dict[str, Any], dict[str, Any]]],
    template_path: Path,
    output_path: Path,
    mapping_path: Path,
    processed_paths: Iterable[Path] | None = None,
    failed_files: list[dict[str, str]] | None = None,
    report_path: Path | None = None,
    excluded_files: list[dict[str, str]] | None = None,
) -> WriteSummary:
    mapping = load_mapping(mapping_path)
    template = load_template(template_path)
    workbook = create_output_workbook(template)
    sheet = workbook["Equipment List"]

    thin = Side(style="thin", color="000000")
    data_border = Border(left=thin, right=thin, top=thin, bottom=thin)
    data_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    start_row = int(mapping.get("start_row", HEADER_ROWS + 1))
    columns = mapping.get("columns", {})

    detail_rows = list(detail_rows)
    processed_paths = list(processed_paths or [])
    failed_files = failed_files or []
    excluded_files = excluded_files or []
    processed_names = {clean_source_file_name(path.name) for path in processed_paths}
    written_rows = 0
    source_files: set[Path] = set()
    rows_by_source: dict[str, int] = {}
    files_without_tag_or_pid: set[str] = set()
    column_stats: dict[str, dict[str, Any]] = {
        str(column): {
            "name": rule.get("name", ""),
            "filled": 0,
            "total": 0,
            "fill_rate": 0.0,
            "required": bool(rule.get("required", False)),
        }
        for column, rule in columns.items()
    }
    row_reports: list[dict[str, Any]] = []

    eligible_rows = [
        (source_path, extracted, detail)
        for source_path, extracted, detail in detail_rows
        if has_valid_equipment_identifier(detail.get("位号"))
        and has_valid_equipment_identifier(detail.get("PID号"))
    ]
    for source_path, extracted, detail in detail_rows:
        if not has_valid_equipment_identifier(detail.get("位号")) or not has_valid_equipment_identifier(detail.get("PID号")):
            files_without_tag_or_pid.add(clean_source_file_name(extracted.get(SOURCE_FILE_KEY) or source_path.name))

    failed_names = {item.get("source_file") for item in failed_files}
    detail_source_names = {
        clean_source_file_name(extracted.get(SOURCE_FILE_KEY) or source_path.name)
        for source_path, extracted, _ in detail_rows
    }
    for path in processed_paths:
        source_name = clean_source_file_name(path.name)
        if source_name not in detail_source_names and source_name not in failed_names:
            files_without_tag_or_pid.add(source_name)

    for sequence, (source_path, extracted, detail) in enumerate(eligible_rows, start=1):
        source_files.add(source_path)
        source_name = clean_source_file_name(extracted.get(SOURCE_FILE_KEY) or source_path.name)
        processed_names.add(source_name)
        rows_by_source[source_name] = rows_by_source.get(source_name, 0) + 1
        row_index = start_row + sequence - 1
        context = {
            "detail": detail,
            "public": extracted.get(PUBLIC_FIELDS_KEY) or {},
            "source_file": source_name,
        }
        tag_no = detail.get("位号")
        pid_no = detail.get("PID号")

        row_values: dict[str, Any] = {}
        field_sources: dict[str, str | None] = {}
        missing_required: list[str] = []
        for column_text, rule in columns.items():
            column = int(column_text)
            value, source = resolve_value_with_source(rule, context, sequence, column)
            if column == 3:
                from src.equipment_name_translation import bilingual_equipment_name
                value = bilingual_equipment_name(value)
            cell = sheet.cell(row=row_index, column=column)
            export_value = "" if column == 21 and (value is None or isinstance(value, str) and not value.strip()) else finalize_export_value(value)
            cell.value = _rich_text(export_value, bold=False, chinese_font="微软雅黑")
            cell.font = Font(name="微软雅黑", bold=False, size=8)
            cell.border = data_border
            cell.alignment = data_alignment
            column_stats[column_text]["total"] += 1
            if value not in (None, ""):
                column_stats[column_text]["filled"] += 1
            elif rule.get("required"):
                missing_required.append(column_text)
            row_values[column_text] = export_value
            field_sources[column_text] = source
        written_rows += 1
        row_reports.append(
            {
                "excel_row": row_index,
                "sequence": sequence,
                "source_file": source_name,
                "tag_no": tag_no,
                "pid_no": pid_no,
                "values": row_values,
                "field_sources": field_sources,
                "missing_required_columns": missing_required,
                "validation_issues": (extracted.get(PUBLIC_FIELDS_KEY) or {}).get('字段校验', []),
            }
        )

    for stats in column_stats.values():
        total = stats["total"]
        stats["fill_rate"] = round(stats["filled"] / total, 4) if total else 0.0

    file_reports = [
        {
            "source_file": clean_source_file_name(path.name),
            "path": str(path),
            "written_rows": rows_by_source.get(clean_source_file_name(path.name), 0),
            "missing_tag_or_pid": clean_source_file_name(path.name) in files_without_tag_or_pid,
        }
        for path in processed_paths
    ]

    report = {
        "summary": {
            "processed_files": len(processed_paths),
            "source_files": len(source_files),
            "written_rows": written_rows,
            "files_without_tag_or_pid": len(files_without_tag_or_pid),
            "failed_files": len(failed_files),
            "excluded_files": len(excluded_files),
        },
        "files": file_reports,
        "rows_by_source_file": rows_by_source,
        "files_without_tag_or_pid": sorted(files_without_tag_or_pid),
        "failed_files": failed_files,
        "excluded_files": excluded_files,
        "column_fill_rates": column_stats,
        "rows": row_reports,
    }

    from src.equipment_list_cover import configure_print_and_fill_pages
    report["summary"]["equipment_list_page_count"] = configure_print_and_fill_pages(workbook)
    report["summary"]["workbook_page_count"] = report["summary"]["equipment_list_page_count"] + 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)
    from src.equipment_list_cover import restore_cover_textboxes
    restore_cover_textboxes(output_path)
    report_path = Path(report_path or default_report_path(output_path))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return WriteSummary(
        output=output_path,
        report_path=report_path,
        report=report,
        processed_files=report["summary"]["processed_files"],
        source_files=len(source_files),
        written_rows=written_rows,
    )


def write_equipment_list_from_files(
    source_files: Iterable[Path],
    template_path: Path = DEFAULT_TEMPLATE,
    output_path: Path = DEFAULT_OUTPUT,
    mapping_path: Path = DEFAULT_MAPPING,
    *,
    extract_workbook=None,
) -> WriteSummary:
    template_path = Path(template_path)
    output_path = Path(output_path)
    mapping_path = Path(mapping_path)
    processed_paths, detail_rows, failed_files, excluded_files = collect_extracted_details_from_paths(
        source_files, extract_workbook=extract_workbook,
    )
    return _write_equipment_list_from_details(
        detail_rows, template_path, output_path, mapping_path, processed_paths, failed_files, excluded_files=excluded_files
    )


def write_equipment_list_from_extractions(
    extractions: Iterable[tuple[Path, dict[str, Any]]],
    template_path: Path = DEFAULT_TEMPLATE,
    output_path: Path = DEFAULT_OUTPUT,
    mapping_path: Path = DEFAULT_MAPPING,
) -> WriteSummary:
    """Build an Equipment List from already extracted, PID-qualified JSON data."""
    processed_paths: list[Path] = []
    detail_rows: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    excluded_files: list[dict[str, str]] = []
    for source_path, extracted in extractions:
        source_path = Path(source_path)
        ensure_equipment_detail_fields(extracted)
        if is_deleted_source_file(source_path):
            excluded_files.append({
                "source_file": clean_source_file_name(source_path.name),
                "path": str(source_path),
                "reason": "文件名标记为删除",
            })
            continue
        processed_paths.append(source_path)
        for detail in extracted.get(DETAIL_ROWS_KEY) or []:
            detail_rows.append((source_path, extracted, detail))
    return _write_equipment_list_from_details(
        detail_rows,
        Path(template_path),
        Path(output_path),
        Path(mapping_path),
        processed_paths,
        [],
        excluded_files=excluded_files,
    )


def write_equipment_list(
    source_dir: Path = DEFAULT_SOURCE_DIR,
    template_path: Path = DEFAULT_TEMPLATE,
    output_path: Path = DEFAULT_OUTPUT,
    mapping_path: Path = DEFAULT_MAPPING,
) -> WriteSummary:
    source_dir = Path(source_dir)
    template_path = Path(template_path)
    output_path = Path(output_path)
    mapping_path = Path(mapping_path)
    processed_paths, detail_rows, failed_files, excluded_files = collect_extracted_details_from_paths(workbook_paths(source_dir))
    return _write_equipment_list_from_details(
        detail_rows, template_path, output_path, mapping_path, processed_paths, failed_files, excluded_files=excluded_files
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fill Equipment List from extracted Excel JSON")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR, help="Directory containing .xls/.xlsx/.xlsm source files")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="Blank Equipment List template")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output .xlsx path")
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING, help="JSON mapping rules")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = write_equipment_list(args.source_dir, args.template, args.output, args.mapping)
    print(f"Wrote {summary.written_rows} rows from {summary.source_files} files to {summary.output}")
    print(f"Report: {summary.report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
