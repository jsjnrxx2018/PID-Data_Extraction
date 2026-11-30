"""从阀门 Excel 的字段标签生成稳定的业务 JSON。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

try:
    from brand_normalizer import standardize_brand_fields
except ModuleNotFoundError:  # pragma: no cover - package import fallback
    from .brand_normalizer import standardize_brand_fields

try:
    from extraction_validation import clean_upload_name, document_number_from_name, invalid_metadata, validate_design_fields, extract_unit, is_unit_text, join_value_unit, normalize_pressure_audit, normalize_pressure_fields, normalize_pressure_value, normalize_temperature_fields, normalize_temperature_value
except ModuleNotFoundError:
    from .extraction_validation import clean_upload_name, document_number_from_name, invalid_metadata, validate_design_fields, extract_unit, is_unit_text, join_value_unit, normalize_pressure_audit, normalize_pressure_fields, normalize_pressure_value, normalize_temperature_fields, normalize_temperature_value


OOXML_SUFFIXES = {".xlsx", ".xlsm"}
STABLE_FIELDS = ("位号", "PID号", "设备名称", "设计温度", "设计压力", "接口尺寸", "供应商", "型号", "文件编号")


@dataclass(frozen=True)
class Cell:
    sheet: str
    row: int
    column: int
    value: Any
    row_span: int = 1
    column_span: int | None = None


def _normalize(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _read_xls(path: Path) -> list[Cell]:
    import xlrd

    workbook = xlrd.open_workbook(str(path), formatting_info=True)
    cells: list[Cell] = []
    for sheet in workbook.sheets():
        anchors: dict[tuple[int, int], tuple[int, int]] = {}
        spans = {}
        for row_low, row_high, col_low, col_high in sheet.merged_cells:
            spans[(row_low, col_low)] = (row_high - row_low, col_high - col_low)
            for row in range(row_low, row_high):
                for column in range(col_low, col_high):
                    anchors[(row, column)] = (row_low, col_low)

        seen: set[tuple[int, int]] = set()
        for row in range(sheet.nrows):
            for column in range(sheet.ncols):
                anchor = anchors.get((row, column), (row, column))
                if anchor in seen:
                    continue
                seen.add(anchor)
                value = _normalize(sheet.cell_value(*anchor))
                if value is not None:
                    cells.append(Cell(sheet.name, anchor[0], anchor[1], value, *spans.get(anchor, (1, 1))))
    return cells


def _read_ooxml(path: Path) -> list[Cell]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, data_only=True, read_only=False)
    cells: list[Cell] = []
    for sheet in workbook.worksheets:
        anchors: dict[tuple[int, int], tuple[int, int]] = {}
        spans = {}
        for merged_range in sheet.merged_cells.ranges:
            min_column, min_row, max_column, max_row = merged_range.bounds
            spans[(min_row - 1, min_column - 1)] = (max_row - min_row + 1, max_column - min_column + 1)
            for row in range(min_row, max_row + 1):
                for column in range(min_column, max_column + 1):
                    anchors[(row - 1, column - 1)] = (min_row - 1, min_column - 1)

        seen: set[tuple[int, int]] = set()
        for row in range(sheet.max_row):
            for column in range(sheet.max_column):
                anchor = anchors.get((row, column), (row, column))
                if anchor in seen:
                    continue
                seen.add(anchor)
                value = _normalize(sheet.cell(anchor[0] + 1, anchor[1] + 1).value)
                if value is not None:
                    cells.append(Cell(sheet.title, anchor[0], anchor[1], value, *spans.get(anchor, (1, 1))))
    workbook.close()
    return cells


def _read_cells(path: Path) -> list[Cell]:
    suffix = path.suffix.lower()
    if suffix == ".xls":
        return _read_xls(path)
    if suffix in OOXML_SUFFIXES:
        return _read_ooxml(path)
    raise ValueError(f"暂不支持该文件格式：{suffix}，仅支持 .xls、.xlsx、.xlsm")


def _text(value: Any) -> str:
    return value.casefold().strip() if isinstance(value, str) else ""


def _is_label(value: Any) -> bool:
    if invalid_metadata(value):
        return True
    text = _text(value)
    return bool(
        re.search(
            r"\b(document|tag|p\s*&?\s*id|design|manufacturer|supplier|vendor|model|"
            r"connection|size|inlet|outlet|branch)\b|"
            r"位号|设计温度|设计压力|供应商|型号|接口尺寸|主进口|主出口|支路|文件编号",
            text,
        )
    )


def _right_value(label: Cell, cells: Iterable[Cell]) -> Any:
    candidates = sorted(
        (cell for cell in cells if cell.sheet == label.sheet and cell.row == label.row and cell.column > label.column),
        key=lambda cell: cell.column,
    )
    if not candidates or _is_label(candidates[0].value):
        return None
    return candidates[0].value


def _below_value(label: Cell, cells: Iterable[Cell]) -> Any:
    candidates = sorted(
        (cell for cell in cells if cell.sheet == label.sheet and cell.column == label.column and cell.row > label.row),
        key=lambda cell: cell.row,
    )
    if not candidates or _is_label(candidates[0].value):
        return None
    return candidates[0].value


def _value_for_label(label: Cell, cells: Iterable[Cell]) -> Any:
    if re.search(r'design\s*(?:pressure|temperature)|设计压力|设计温度', _text(label.value)):
        cell, _ = _design_value_cell(label, list(cells))
        return cell.value if cell else None
    if re.search(r"\bdocument\s*name\b|文档名称", _text(label.value)):
        return _below_value(label, cells)
    if re.search(r"\bdocument\s*(?:no\.?|number)\b|文件编号", _text(label.value)):
        # Only the adjacent value belongs to this field; never jump to a later row.
        cells = list(cells)
        positions = [(label.row + label.row_span, label.column),
                     (label.row, label.column + (label.column_span or 1))]
        for row, column in positions:
            for cell in cells:
                if (cell.sheet == label.sheet and cell.row == row and cell.column == column
                        and not _is_label(cell.value)):
                    return cell.value
        return None
    return _right_value(label, cells) or _below_value(label, cells)


def _cell_ref(cell: Cell) -> dict:
    return {'sheet': cell.sheet, 'row': cell.row + 1, 'column': cell.column + 1, 'text': cell.value}


def _design_value_cell(label: Cell, cells: list[Cell]) -> tuple[Cell | None, Cell | None]:
    """Find the same-field value, allowing a dedicated unit before or after it."""
    right = sorted((c for c in cells if c.sheet == label.sheet and c.row == label.row and c.column > label.column), key=lambda c: c.column)
    below = sorted((c for c in cells if c.sheet == label.sheet and c.column == label.column and c.row > label.row), key=lambda c: c.row)
    for candidates, horizontal in ((right, True), (below, False)):
        if not candidates or _is_label(candidates[0].value):
            continue
        first = candidates[0]
        second = candidates[1] if len(candidates) > 1 else None
        adjacent = second is not None and (
            second.column == first.column + (first.column_span or 1) if horizontal
            else second.row == first.row + first.row_span
        )
        if is_unit_text(first.value):
            if adjacent and not _is_label(second.value) and not is_unit_text(second.value):
                return second, first
            continue
        return first, second if adjacent and is_unit_text(second.value) else None
    return None, None


def _public_design_evidence(label: Cell | None, cells: list[Cell]) -> dict:
    if label is None:
        return {}
    value, unit_cell = _design_value_cell(label, cells)
    evidence = {'label': _cell_ref(label)}
    if value is not None:
        evidence['value_cell'] = _cell_ref(value)
    if value is not None and extract_unit(value.value):
        evidence.update(unit=extract_unit(value.value), unit_source='value')
    elif unit_cell is not None:
        evidence.update(unit=extract_unit(unit_cell.value), unit_source='unit_cell', unit_cell=_cell_ref(unit_cell))
    elif extract_unit(label.value):
        evidence.update(unit=extract_unit(label.value), unit_source='header')
    return evidence


def _score_field(field: str, label: Cell) -> int:
    text = _text(label.value)
    if field == "位号":
        return 100 if re.search(r"\btag\s*(?:no\.?|number)\b|位号", text) else 0
    if field == "PID号":
        return 100 if re.search(r"\bp\s*&?\s*id\s*(?:no\.?|number)?\b|pid号", text) else 0
    if field == "设备名称":
        if re.fullmatch(r"document\s*name|文档名称", text):
            return 200
        return 100 if re.search(r"\bequipment\s*name\b|设备名称", text) else 0
    if field == "设计温度":
        return 100 if "design temperature" in text or "设计温度" in text else 0
    if field == "设计压力":
        return 100 if "design pressure" in text or "设计压力" in text else 0
    if field in {"供应商", "型号"} and re.search(r"\b(?:motor|actuator|positioner|gear\s*box|gear\s*reducer)\b|电机|执行器|定位器|减速机", text):
        return 0
    if field == "供应商":
        if "供应商" in text or "制造商" in text:
            return 100
        return 90 if re.search(r"\b(supplier|vendor|manufacturer|manufacture)\b", text) else 0
    if field == "型号":
        if "actuator" in text or "执行器" in text or "model cond" in text or "模型状态" in text:
            return 0
        return 100 if "型号" in text or re.fullmatch(r"model(?:\s+(?:number|no\.?))?", text) else 0
    if field == "文件编号":
        if "client" in text:
            return 0
        if re.fullmatch(r"document\s*(?:no\.?|number)\s*(?:文件编号)?|文件编号", text):
            cover = re.fullmatch(r"front\s*page|cover(?:\s*page)?|封面|首页", label.sheet.strip(), re.I)
            return 300 if cover else 200
        return 100 if re.search(r"\bdocument\s*(?:no\.?|number)\b|文件编号", text) else 0
    return 0


def _is_column_header(field: str, value: Any) -> bool:
    """Distinguish a column label from a real Tag/PID value.

    Values such as ``PID-101`` are common in the data rows.  Treating every
    cell containing the letters PID as a header causes the first data row to
    be discarded and can make the wrong sheet win.  Header detection therefore
    requires the actual label form (P&ID, PID No., Tag No., or Chinese label).
    """
    text = _text(value)
    if field == "位号":
        if re.search(r"物料|标准码|location|设备/管道号", text):
            return False
        return bool(
            re.search(r"\btag\s*(?:no\.?|number)\b|\bitem\s*no\.?\b|位号|设备位号", text)
        )
    if field == "PID号":
        return bool(re.search(r"\bp\s*&\s*id\b|\bpid\s*(?:no\.?|number)\b|pid(?:号|图号)|p&id图号", text))
    return False


def _is_table_header_for_public_field(label: Cell, cells: list[Cell]) -> bool:
    """Reject repeated item-list headers when finding workbook-level fields."""
    row_values = {
        re.sub(r"\s+", " ", str(cell.value)).strip().casefold()
        for cell in cells
        if cell.sheet == label.sheet and cell.row == label.row
    }
    header_markers = {
        "物料编码", "数据表号", "序号", "类型", "描述", "采购数量",
        "item code", "material code", "data sheet no.", "no.", "type", "description",
    }
    return len(row_values & header_markers) >= 2


def _is_detail_table_header(label: Cell, cells: list[Cell]) -> bool:
    """Return whether a label belongs to a multi-row tag/PID detail header.

    Some workbooks put the tag and PID labels on row 1, then put the
    connection/temperature/model sub-labels on rows 2 and 3.  Those labels
    are detail fields, not workbook-level public fields.
    """
    same_sheet = [cell for cell in cells if cell.sheet == label.sheet]
    tag_rows = {cell.row for cell in same_sheet if _score_field("位号", cell) > 0}
    pid_rows = {cell.row for cell in same_sheet if _score_field("PID号", cell) > 0}
    header_rows = tag_rows & pid_rows
    return any(0 <= label.row - row <= 2 for row in header_rows)


def _sheet_priority(sheet_name: str) -> int:
    """Prefer equipment detail sheets over covers and summary sheets.

    Workbooks in this project commonly contain a cover, a summary, and a
    detail sheet named ``清单`` or ``List中英文``.  The same workbook may use
    other List variants, so the rule is name-based but still keeps summary
    sheets as a last-resort fallback.
    """
    text = re.sub(r"\s+", "", str(sheet_name)).casefold()
    if text in {"清单", "list中英文"}:
        return 0
    if "清单" in text and not any(marker in text for marker in ("汇总", "summary")):
        return 1
    if "list" in text and not any(marker in text for marker in ("汇总", "summary", "total")):
        return 2
    if any(marker in text for marker in ("汇总", "summary", "total")):
        return 50
    return 10


def _find_field(
    field: str,
    cells: list[Cell],
    preferred_label: Cell | None = None,
) -> tuple[Any, Cell | None]:
    candidates: list[tuple[int, Cell]] = []
    for cell in cells:
        score = _score_field(field, cell)
        if score and field in {"设备名称", "型号", "设计压力", "设计温度", "供应商"} and (
            _is_table_header_for_public_field(cell, cells)
            or _is_detail_table_header(cell, cells)
        ):
            continue
        if score:
            if preferred_label and preferred_label.sheet == cell.sheet:
                score += 1_000 - min(abs(preferred_label.row - cell.row), 999)
            candidates.append((score, cell))

    for _, label in sorted(candidates, key=lambda item: (-item[0], item[1].sheet, item[1].row, item[1].column)):
        value = _value_for_label(label, cells)
        if value is not None and not invalid_metadata(value):
            return value, label
    return None, None


GENERIC_EQUIPMENT_NAMES = {
    "non-control component",
    "non control component",
    "非控制元件",
}


def _is_generic_equipment_name(value: Any) -> bool:
    return isinstance(value, str) and value.strip().casefold() in GENERIC_EQUIPMENT_NAMES


def _datasheet_title(cells: list[Cell]) -> str | None:
    # Support titles within the marker cell and in the following merged row.
    for cell in cells:
        if not isinstance(cell.value, str):
            continue
        if cell.row > 2 or "frontpage" in cell.sheet.casefold():
            continue
        match = re.match(r"^\s*(?:datasheet|数据表)(?:\s+|\s*/\s*)(\S.*?)\s*$", cell.value, re.I | re.S)
        if match:
            title = re.sub(r"\s+", " ", match.group(1)).strip(" -:/")
            if title:
                return title
        if (cell.row <= 2 and "frontpage" not in cell.sheet.casefold()
                and re.fullmatch(r"\s*(?:datasheet|\u6570\u636e\u8868)\s*", cell.value, re.I)):
            below = sorted((candidate for candidate in cells
                if candidate.sheet == cell.sheet and candidate.column == cell.column
                and cell.row + cell.row_span <= candidate.row <= cell.row + cell.row_span + 1),
                key=lambda candidate: candidate.row)
            for candidate in below:
                if isinstance(candidate.value, str) and not invalid_metadata(candidate.value):
                    title = re.sub(r"\s+", " ", candidate.value).strip()
                    if title and not re.fullmatch(r"rev\.?|no\.?|item|description", title, re.I):
                        return title
    return None


def _base_equipment_name_with_fallback(source: Path, cells: list[Cell]) -> tuple[Any, str]:
    list_sheet_names = {"list中英文", "equipmentlist", "list", "清单", "阀门清单明细（模板）"}
    list_cells = [
        cell for cell in cells
        if re.sub(r"\s+", "", str(cell.sheet)).casefold() in list_sheet_names
    ]

    # Existing equipment-list tabs take priority, but only when the specified
    # EQUIPMENT NAME / 设备名称 column header is present.
    headers = []
    for cell in list_cells:
        label = re.sub(r"\s+", " ", _text(cell.value)).strip().casefold()
        compact = re.sub(r"[\s/]+", "", label)
        if compact in {"equipmentname", "equipmentname设备名称", "设备名称"}:
            headers.append(cell)
    for header in sorted(headers, key=lambda item: (item.row, item.column)):
        value = _value_for_label(header, list_cells)
        if value is not None and not invalid_metadata(value) and not _is_generic_equipment_name(value):
            return value, "equipment_list"

    title = _datasheet_title(cells)
    if title and not _is_generic_equipment_name(title):
        return title, "datasheet_title"

    # Exceptional list documents retain their original identity in full.
    abnormal_title = any(
        isinstance(cell.value, str)
        and re.fullmatch(r"\s*(?:数据表\s*(?:号|编号)|datasheet\s*(?:no\.?|number))\s*", cell.value, re.I)
        for cell in cells
    )
    list_document = bool(re.search(r"(?:^|_)list(?:_|$)|清单", Path(clean_upload_name(source.name)).stem, re.I))
    if abnormal_title or list_document:
        frontpage = [cell for cell in cells if "frontpage" in cell.sheet.casefold()]
        document_name = _find_field("设备名称", frontpage)[0]
        if isinstance(document_name, str) and document_name.strip() and not invalid_metadata(document_name):
            return document_name.strip(), "document_name_full"
        return clean_upload_name(source.name), "filename_full"

    document_name = _find_field("设备名称", cells)[0]
    if isinstance(document_name, str) and document_name.strip():
        first_segment = document_name.strip().split("_", 1)[0].strip()
        if first_segment and not _is_generic_equipment_name(first_segment):
            return first_segment, "document_name"

    filename = Path(clean_upload_name(source.name)).stem
    parts = filename.split("_")
    if len(parts) >= 3 and document_number_from_name(source.name):
        fallback = parts[1].strip()
    else:
        fallback = re.sub(r"^[A-Z]{2}\d{2}-\d{4}-[A-Z]-\d+_", "", filename, flags=re.I).strip()
    return (fallback or None), "filename"


def _ball_valve_operation(value: Any, valve_name: str = "Ball Valve") -> str | None:
    text = str(value or "").casefold()
    # Underscores in document/file names are separators, not word characters.
    text = text.replace("_", " ")
    manual = "手动" in text or bool(re.search(r"\bmanual\b", text))
    pneumatic = "气动" in text or bool(re.search(r"\bpneumatic\b", text))
    if manual == pneumatic:
        return None
    return f"Manual {valve_name}" if manual else f"Pneumatic {valve_name}"


def _equipment_name_with_fallback(source: Path, cells: list[Cell]) -> tuple[Any, str]:
    name, origin = _base_equipment_name_with_fallback(source, cells)
    normalized = re.sub(r"\s+", " ", str(name or "")).strip().casefold()
    # Keep explicit operation modes, including Chinese and existing bilingual names.
    if re.search(r"\b(?:manual|pneumatic)\b|手动|气动", normalized.replace("_", " ")):
        return name, origin
    if normalized in {"ball valve", "球阀"}:
        valve_name, provenance = "Ball Valve", "ball_valve"
    elif re.fullmatch(r"2\s*-?\s*way\s+diaphragm\s+valve", normalized):
        valve_name, provenance = "2-Way Diaphragm Valve", "two_way_diaphragm_valve"
    elif re.search(r"\bvalve\b|阀", normalized.replace("_", " ")):
        valve_name, provenance = str(name).strip(), "valve_operation"
    else:
        return name, origin
    frontpage_cells = [cell for cell in cells if "frontpage" in cell.sheet.casefold()]
    document_name = _find_field("设备名称", frontpage_cells)[0]
    for text, source_kind in ((document_name, "document_name"),
                              (clean_upload_name(source.name), "filename")):
        refined = _ball_valve_operation(text, valve_name)
        if refined:
            # Chinese valve names keep their language; English names use the prefix.
            if re.search(r"[\u3400-\u9fff]", valve_name):
                refined = ("手动" if refined.startswith("Manual ") else "气动") + valve_name
            return refined, f"{provenance}_{source_kind}"
    return name, origin


def _interface_key(label: Cell) -> str | None:
    text = _text(label.value)
    n_match = re.search(r"\bn\s*([1-6])\b", text)
    if n_match and ("connection size" in text or "接口尺寸" in text):
        return f"N{n_match.group(1)}"
    if "main inlet size" in text or "主进口尺寸" in text:
        return "主进口尺寸"
    if "main outlet size" in text or "主出口尺寸" in text:
        return "主出口尺寸"
    if "branch size" in text or "支路尺寸" in text:
        return "支路尺寸"
    return None


def _extract_interfaces(cells: list[Cell]) -> dict[str, Any] | None:
    interfaces: dict[str, Any] = {}
    for cell in cells:
        key = _interface_key(cell)
        if key and key not in interfaces:
            interfaces[key] = _value_for_label(cell, cells)

    if not interfaces:
        return None
    if any(key.startswith("N") for key in interfaces):
        return {f"N{number}": interfaces.get(f"N{number}") for number in range(1, 7)}
    return {
        key: interfaces.get(key)
        for key in ("主进口尺寸", "主出口尺寸", "支路尺寸")
        if key in interfaces
    }


def _extract_tag_pid_pairs(cells: list[Cell]) -> list[dict[str, Any]]:
    """Read row-aligned Tag No./PID No. table columns without RAG inference."""
    by_sheet: dict[str, list[Cell]] = {}
    for cell in cells:
        by_sheet.setdefault(cell.sheet, []).append(cell)
    sheet_results: list[tuple[int, int, list[dict[str, Any]]]] = []
    for sheet_index, (sheet, sheet_cells) in enumerate(by_sheet.items()):
        tag_headers = [cell for cell in sheet_cells if _is_column_header("位号", cell.value)]
        pid_headers = [cell for cell in sheet_cells if _is_column_header("PID号", cell.value)]
        sheet_pairs: list[dict[str, Any]] = []
        for tag_header in tag_headers:
            pid_header = next((cell for cell in pid_headers if cell.row == tag_header.row), None)
            if pid_header is None:
                continue
            values = {(cell.row, cell.column): cell.value for cell in sheet_cells}
            headers = _detail_headers(sheet_cells, tag_header.row, tag_header.column, pid_header.column)
            rows = sorted({row for row, _ in values if row > tag_header.row})
            for row in rows:
                tag = values.get((row, tag_header.column))
                pid = values.get((row, pid_header.column))
                if not isinstance(tag, str) or not isinstance(pid, str):
                    continue
                tag, pid = tag.strip(), pid.strip()
                if not tag or not pid or tag.upper() == "N/A" or pid.upper() == "N/A":
                    continue
                if _is_column_header("位号", tag) or _is_column_header("PID号", pid):
                    continue
                fields = _detail_row_fields(headers, values, row)
                detail = {
                    "序号": len(sheet_pairs) + 1,
                    "位号": tag,
                    "PID号": pid,
                    "字段": fields,
                    # Internal provenance used for workbook-level fallbacks.
                    # It is removed before the public JSON is returned.
                    "_source_sheet": sheet,
                    "_source_sheet_index": sheet_index,
                }
                evidence = {}
                for column, aliases in headers.items():
                    for field in ('设计压力', '设计温度'):
                        if field in aliases and values.get((row, column)) is not None:
                            unit = extract_unit(fields.get(field)) or extract_unit(aliases[0])
                            evidence[field] = {'sheet': sheet, 'row': row + 1, 'column': column + 1,
                                               'header': aliases[0], 'raw_value': values[(row, column)],
                                               'unit': unit, 'unit_source': 'value_or_paired_unit' if extract_unit(fields.get(field)) else 'header'}
                            unit_column = _detail_unit_column(headers, values, row, aliases[0])
                            if unit_column is not None:
                                evidence[field]['unit_cell'] = {'sheet': sheet, 'row': row + 1,
                                                                'column': unit_column + 1, 'text': values[(row, unit_column)]}
                item_evidence = _detail_item_number_evidence(headers, values, row, sheet)
                if item_evidence:
                    evidence["ITEM NO. 物料编码"] = item_evidence
                if evidence:
                    detail['字段依据'] = evidence
                sheet_pairs.append(detail)
            if sheet_pairs:
                break
        if sheet_pairs:
            sheet_results.append((_sheet_priority(sheet), sheet_index, sheet_pairs))

    if not sheet_results:
        return []
    _, _, selected = min(sheet_results, key=lambda item: (item[0], item[1]))
    return selected


def _clean_header(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""


def _normalized_item_number_label(value: Any) -> str:
    """Normalize the label variants used for a material/item number."""
    return re.sub(r"\s+", " ", _clean_header(value)).strip(" /：:").casefold()


def _is_item_number_label(value: Any) -> bool:
    """Return whether a cell labels a material/item number, not an equipment tag."""
    text = _normalized_item_number_label(value)
    if not text or re.search(
        r"设备\s*/?\s*位号|设备位号|tag\s*(?:no\.?|number)|location|"
        r"滤壳|滤芯|housing|element|cartridge|shell",
        text,
        re.I,
    ):
        return False
    return bool(
        re.fullmatch(r"item\s*(?:no\.?|number|code)|material\s*(?:no\.?|number|code)", text, re.I)
        or re.search(r"物料编码|物料号|料号", text, re.I)
        or re.fullmatch(r"标准\s*(?:码|号|编号)", text, re.I)
        or re.fullmatch(r"standard\s*(?:code|no\.?|number)", text, re.I)
        or re.search(r"(?:item|material)\s*(?:no\.?|number|code)", text, re.I)
    )


def _item_number_fallback_reason(label: Any) -> str:
    """Keep legacy evidence text for Item No. while naming new label variants."""
    text = _normalized_item_number_label(label)
    if re.search(r"item\s*(?:no\.?|number|code)|material\s*(?:no\.?|number|code)|物料编码|物料号|料号", text, re.I):
        return "明细 Sheet 无物料编码，回溯前序 Sheet 的 Item No."
    return "明细 Sheet 无物料编码，回溯前序 Sheet 的 Item No./标准码"


def _is_valid_item_number(value: Any) -> bool:
    """Reject headers and missing markers before writing a material number."""
    if value is None or invalid_metadata(value):
        return False
    text = _clean_header(value)
    if not text or _is_item_number_label(text):
        return False
    # A List/清单 header can be mistaken for a detail-row value.  In the
    # source layout the cell next to ITEM NO. is often ``REMARKS 备注``;
    # that label must never become a material number.
    if re.search(r"\bremarks?\b|备注", text, re.I):
        return False
    if re.fullmatch(r"(?:rev(?:ision)?\.?|date|document\s*(?:no\.?|number|name)|status|value|unit|值|单位)", text, re.I):
        return False
    return True


def _item_number_right_value(sheet_cells: list[Cell], label: Cell) -> tuple[Any, Cell | None]:
    """Read the first valid value immediately to the right of an item label.

    A following metadata label (for example ``Rev.`` or ``Date``) stops the
    scan.  This prevents a later value from another field being misclassified
    as the item number.
    """
    start_column = label.column + (label.column_span or 1)
    candidates = sorted(
        (cell for cell in sheet_cells if cell.row == label.row and cell.column >= start_column),
        key=lambda cell: cell.column,
    )
    for candidate in candidates:
        if _is_valid_item_number(candidate.value):
            return candidate.value, candidate
        if invalid_metadata(candidate.value) or _is_label(candidate.value):
            return None, None
    return None, None


def _detail_item_number_evidence(
    headers: dict[int, tuple[str, ...]],
    values: dict[tuple[int, int], Any],
    row: int,
    sheet: str,
) -> dict[str, Any] | None:
    """Return evidence for a material number already present in the list row."""
    for column, aliases in headers.items():
        if not any(_is_item_number_label(alias) for alias in aliases):
            continue
        value = values.get((row, column))
        if not _is_valid_item_number(value):
            continue
        # Canonicalize all supported list labels for downstream mapping.
        # The caller has already populated the alias values in ``fields``.
        return {
            "sheet": sheet,
            "row": row + 1,
            "column": column + 1,
            "label": aliases[0],
            "value": value,
            "reason": "明细 Sheet 直接提取",
        }
    return None


def _item_number_from_previous_sheets(
    cells: list[Cell],
    detail: dict[str, Any],
) -> tuple[Any, dict[str, Any] | None]:
    """Find an item number in a Sheet preceding the selected detail Sheet."""
    source_index = detail.get("_source_sheet_index")
    source_sheet = detail.get("_source_sheet")
    if not isinstance(source_index, int) or not source_sheet:
        return None, None

    sheet_order = list(dict.fromkeys(cell.sheet for cell in cells))
    by_sheet = {sheet: [cell for cell in cells if cell.sheet == sheet] for sheet in sheet_order}
    for index in range(min(source_index, len(sheet_order) - 1) - 1, -1, -1):
        sheet = sheet_order[index]
        sheet_cells = by_sheet[sheet]
        labels = sorted(
            (cell for cell in sheet_cells if _is_item_number_label(cell.value)),
            key=lambda cell: (cell.row, cell.column),
        )
        for label in labels:
            value, value_cell = _item_number_right_value(sheet_cells, label)
            if value_cell is not None:
                return value, {
                    "sheet": sheet,
                    "row": value_cell.row + 1,
                    "column": value_cell.column + 1,
                    "label": label.value,
                    "label_cell": {"row": label.row + 1, "column": label.column + 1},
                    "value": value,
                    "reason": _item_number_fallback_reason(label.value),
                }
    return None, None


def _item_number_from_list_sheets(cells: list[Cell]) -> tuple[Any, dict[str, Any] | None]:
    """Read a workbook-level item number from a List-like Sheet.

    Some parameter lists put ``Item No. 标准码`` in the approval/header area,
    above the Tag/PID table.  It is still the authoritative material number
    for every detail row in that Sheet and must win over a generic ``item
    code`` found on a datasheet.
    """
    sheet_order = list(dict.fromkeys(cell.sheet for cell in cells))
    list_sheets = sorted(
        (
            (_sheet_priority(sheet), index, sheet)
            for index, sheet in enumerate(sheet_order)
            if _sheet_priority(sheet) <= 2
        ),
        key=lambda item: (item[0], item[1]),
    )
    by_sheet = {sheet: [cell for cell in cells if cell.sheet == sheet] for sheet in sheet_order}
    for _, _, sheet in list_sheets:
        sheet_cells = by_sheet[sheet]
        labels = sorted(
            (
                cell
                for cell in sheet_cells
                if _is_item_number_label(cell.value)
                # The Equipment List column header is itself named
                # ``ITEM NO. 物料编码``.  It has a neighbouring ``REMARKS``
                # header, not a material number, so it must not be treated as
                # the workbook-level fallback label.
                and not _is_detail_table_header(cell, cells)
            ),
            key=lambda cell: (cell.row, cell.column),
        )
        for label in labels:
            value, value_cell = _item_number_right_value(sheet_cells, label)
            if value_cell is not None:
                return value, {
                    "sheet": sheet,
                    "row": value_cell.row + 1,
                    "column": value_cell.column + 1,
                    "label": label.value,
                    "label_cell": {"row": label.row + 1, "column": label.column + 1},
                    "value": value,
                    "reason": "List/清单 Sheet 公共信息区直接提取",
                }
    return None, None


def _apply_item_number_fallback(cells: list[Cell], details: list[dict[str, Any]]) -> None:
    """Canonicalize item numbers and apply the supported fallback labels.

    A real value in the selected detail row wins.  Workbook-level values from
    a List/清单 sheet are only a fallback when that row has no material number;
    this prevents a neighbouring header such as ``REMARKS`` from replacing a
    valid row-level Item No. or 标准码 value.
    """
    for detail in details:
        fields = detail.setdefault("字段", {})
        current = None
        for key in ("ITEM NO. 物料编码", "物料编码"):
            value = fields.get(key)
            if _is_valid_item_number(value):
                current = value
                break

        evidence = (detail.get("字段依据") or {}).get("ITEM NO. 物料编码")
        if current is None:
            current, evidence = _item_number_from_list_sheets(cells)
        if current is None:
            current, evidence = _item_number_from_previous_sheets(cells, detail)

        # Always expose the canonical field, including an explicit null when
        # neither the list nor a preceding sheet contains a valid value.
        fields["ITEM NO. 物料编码"] = current
        if evidence:
            detail.setdefault("字段依据", {})["ITEM NO. 物料编码"] = evidence


def _detail_unit_column(headers, values, row, header):
    if not re.search(r"\bvalue(?=\b|值)|值$", header, re.I):
        return None
    prefix = re.split(r"\bvalue(?=\b|值)|值$", header, flags=re.I)[0].strip()
    for column, aliases in headers.items():
        unit_header = aliases[0]
        if re.search(r"\bunit\b|单位", unit_header, re.I):
            unit_prefix = re.split(r"\bunit(?=\b|单位)|单位", unit_header, flags=re.I)[0].strip()
            if unit_prefix == prefix and values.get((row, column)) not in (None, ''):
                return column
    return None


def _detail_row_fields(headers: dict[int, tuple[str, ...]], values: dict, row: int) -> dict[str, Any]:
    fields = {}
    for column, aliases in headers.items():
        value = values.get((row, column))
        if value is None:
            continue
        # Preserve explicit per-row units, never silently label bar as MPa.
        unit_column = _detail_unit_column(headers, values, row, aliases[0])
        if re.search(r"\bvalue(?=\b|值)|值$", aliases[0], re.I):
            unit_value = values.get((row, unit_column))
            value = join_value_unit(value, unit_value)
            if re.search(r"press|pressure|压力|背压", " ".join(aliases), re.I) and not re.search(
                r"temp|temperature|温度", " ".join(aliases), re.I
            ):
                value = normalize_pressure_value(value, unit_value)
            elif re.search(
                r"temp|temperature|温度", " ".join(aliases), re.I
            ):
                value = normalize_temperature_value(value, unit_value)
        for alias in aliases:
            fields[alias] = value
    normalize_pressure_fields(fields)
    normalize_temperature_fields(fields)
    return fields


CONNECTION_FIELD_ALIASES = (
    "CONNECTION 连接",
    "CONNECTION STYLE 连接型式",
    "形式",
)


def _is_valid_connection_value(value: Any) -> bool:
    """Return whether a value can be used as a connection style.

    Connection Type is often stored as a label/value pair on a datasheet,
    while the list sheet stores it as a normal detail column.  Do not allow
    missing markers or another label to leak into the Equipment List.
    """
    if value is None or invalid_metadata(value):
        return False
    text = _clean_header(value)
    if not text or re.fullmatch(r"n\s*/?\s*a|[-–—]+", text, re.I):
        return False
    if re.fullmatch(
        r"(?:connection(?:\s+(?:type|style|standard|size))?|连接(?:类型|形式|标准|尺寸)|"
        r"style|standard|size|形式|标准|尺寸|value|unit|值|单位)",
        text,
        re.I,
    ):
        return False
    return True


def _is_connection_type_label(value: Any) -> bool:
    text = re.sub(r"\s+", " ", _clean_header(value)).casefold()
    return bool(
        re.fullmatch(r"connection type(?:\s+连接类型)?", text)
        or re.fullmatch(r"连接类型(?:\s+connection type)?", text)
    )


def _connection_type_right_value(cells: list[Cell], label: Cell) -> Any:
    """Read the first valid value to the right of a Connection Type label."""
    candidates = sorted(
        (
            cell
            for cell in cells
            if cell.sheet == label.sheet
            and cell.row == label.row
            and cell.column > label.column
        ),
        key=lambda cell: cell.column,
    )
    for candidate in candidates:
        if _is_valid_connection_value(candidate.value):
            return candidate.value
    return None


def _connection_type_fallback(cells: list[Cell]) -> Any:
    """Find a workbook-level Connection Type value with List-first priority."""
    sheet_order = list(dict.fromkeys(cell.sheet for cell in cells))
    sheet_order = [
        sheet
        for _, _, sheet in sorted(
            ((_sheet_priority(sheet), index, sheet) for index, sheet in enumerate(sheet_order)),
            key=lambda item: (item[0], item[1]),
        )
    ]
    by_sheet = {sheet: [cell for cell in cells if cell.sheet == sheet] for sheet in sheet_order}
    for sheet in sheet_order:
        for cell in by_sheet[sheet]:
            if _is_connection_type_label(cell.value):
                value = _connection_type_right_value(by_sheet[sheet], cell)
                if _is_valid_connection_value(value):
                    return value
    return None


def _detail_connection_value(fields: dict[str, Any]) -> Any:
    for alias in CONNECTION_FIELD_ALIASES:
        value = fields.get(alias)
        if _is_valid_connection_value(value):
            return value
    return None


def _looks_like_detail_header(value: Any) -> bool:
    text = _clean_header(value)
    if not text:
        return False
    return bool(
        re.search(
            r"\b(style|standard|size|press|temp|model|connection|supply|pipe|item|"
            r"equipment|p\s*&?\s*id|tag|no\.)\b|"
            r"形式|标准|尺寸|压力|温度|型号|连接|供货|厂家|管道|位号|图号|序号|名称|描述",
            text,
            re.I,
        )
    )


def _detail_headers(
    sheet_cells: list[Cell],
    header_row: int,
    tag_column: int,
    pid_column: int,
) -> dict[int, tuple[str, ...]]:
    """Build semantic aliases from a dynamically located merged header band."""
    by_position = {(cell.row, cell.column): _clean_header(cell.value) for cell in sheet_cells}
    columns = sorted({cell.column for cell in sheet_cells if cell.row == header_row})
    if not columns:
        return {}
    max_column = max(cell.column + (cell.column_span or 1) - 1 for cell in sheet_cells)
    extra_header_rows = []
    rows_by_index: dict[int, list[Cell]] = {}
    for cell in sheet_cells:
        rows_by_index.setdefault(cell.row, []).append(cell)
    merged_end = max(cell.row + cell.row_span - 1 for cell in rows_by_index[header_row])
    for row in sorted(index for index in rows_by_index if index > header_row):
        row_values = [_clean_header(cell.value) for cell in rows_by_index[row]]
        tag = by_position.get((row, tag_column), "")
        pid = by_position.get((row, pid_column), "")
        if tag and pid and not _is_column_header("位号", tag) and not _is_column_header("PID号", pid):
            break
        # Exact vertical merges bound the header even when an intermediate
        # row is blank or labels are split over more than three rows.
        if row <= merged_end or any(_looks_like_detail_header(value) or re.search(r"\b(value|unit)(?=\b|值|单位)|单位|^值$|MPa|°C", value, re.I) for value in row_values):
            extra_header_rows.append(row)
            merged_end = max(merged_end, *(cell.row + cell.row_span - 1 for cell in rows_by_index[row]))
        else:
            break

    header_values: dict[int, list[str]] = {}
    for row in [header_row, *extra_header_rows]:
        row_cells = sorted((cell for cell in sheet_cells if cell.row == row), key=lambda cell: cell.column)
        for index, cell in enumerate(row_cells):
            width = cell.column_span
            # Legacy Cell callers have no merge metadata; restrict inference
            # to the top grouping row. File readers always provide exact spans.
            if width is None:
                next_column = row_cells[index + 1].column if index + 1 < len(row_cells) else max_column + 1
                width = max(1, next_column - cell.column) if row == header_row else 1
            for column in range(cell.column, cell.column + width):
                header_values.setdefault(column, []).append(_clean_header(cell.value))

    aliases: dict[int, tuple[str, ...]] = {}
    for column, parts in header_values.items():
        if column in {tag_column, pid_column} or not parts:
            continue
        compact = " ".join(dict.fromkeys(parts))
        aliases_for_column = [compact]
        upper = compact.upper()
        leaf = parts[-1]
        if re.search(r"\bunit\b|单位", leaf, re.I):
            aliases[column] = (compact,)
            continue
        # Parameter-list workbooks use a parent header such as
        # ``Operation Condition`` and put ``Pressure``/``Temp.`` in the next
        # header row.  Build semantic aliases from the combined header.
        if _is_item_number_label(compact):
            aliases_for_column += ["ITEM NO. 物料编码", "物料编码"]
        elif re.search(r"CONSISTENCY\s*INDEX|\u7a20\u5ea6\u7cfb\u6570", upper):
            aliases_for_column += ["\u7a20\u5ea6\u7cfb\u6570K"]
        elif re.search(r"BEHAVIO[UR]+\s*INDEX|\u7a20\u5ea6\u6307\u6570|\u6d41\u52a8\u6307\u6570", upper):
            aliases_for_column += ["\u6d41\u52a8\u6307\u6570n"]
        elif "MODEL COND" in upper or "模型状态" in compact:
            aliases_for_column += ["MODEL COND. 模型状态"]
        elif "STANDARD" in upper or "标准" in compact:
            aliases_for_column += ["STANDARD", "标准", "CONNECTION STANDARD 连接标准"]
        elif ("SIZE" in upper or "尺寸" in compact) and ("CONNECTION" in upper or "LOCATION" in upper or re.match(r"^(size\b|尺寸|接口尺寸)", compact, re.I)):
            aliases_for_column += ["SIZE", "尺寸", "CONNECTION SIZE 管道连接尺寸"]
        elif (
            "CONNECTION" in upper
            or "连接" in compact
            or "形式" in compact
            or "STYLE" in upper
        ):
            aliases_for_column += [
                "CONNECTION 连接",
                "CONNECTION STYLE 连接型式",
                "形式",
                "Connection Type 连接类型",
            ]
        elif re.search(r"DOWNSTREAM|BACK\s*PRESSURE|出口背压|出口压力|出口温度|压差|DIFFERENTIAL", upper):
            # Keep outlet/differential values in JSON, never alias them to
            # the single inlet operation-pressure/temperature output columns.
            aliases_for_column += [compact]
        elif ("OP." in upper or "OPERATION" in upper or "操作" in compact) and ("TEMP" in upper or "温度" in compact):
            aliases_for_column += ["TEMP.温度", "Temp. 温度", "操作温度"]
        elif ("DES." in upper or "DESIGN" in upper or "设计" in compact) and ("TEMP" in upper or "温度" in compact):
            aliases_for_column += ["设计温度"]
        elif ("OP." in upper or "OPERATION" in upper or "操作" in compact) and ("PRESS" in upper or "压力" in compact):
            aliases_for_column += ["OP. CONDITION 操作条件", "Pressure 压力", "操作压力"]
        elif ("DES." in upper or "DESIGN" in upper or "设计" in compact) and ("PRESS" in upper or "压力" in compact):
            aliases_for_column += ["DES. CONDITION 设计条件", "设计压力"]
        elif "PRESS" in upper or "压力" in compact:
            aliases_for_column += ["PRESSURE 压力", "Pressure 压力", "操作压力"]
        elif "TEMP" in upper or "温度" in compact:
            aliases_for_column += ["TEMP. 温度", "Temp. 温度", "操作温度"]
        elif "MODEL" in upper or "型号" in compact:
            aliases_for_column += ["MODEL NO. 型号", "Model Number 型号", "型号"]
        elif "SUPPLY" in upper or "厂家名称" in compact or "SUP'R" in upper:
            aliases_for_column += ["SUPPLY INFORMATION 供货信息", "SUP'R 厂家名称", "厂家名称"]
        elif "SERVICE FOR" in upper or "用途" in compact:
            aliases_for_column += ["SERVICE FOR 用途", "用途"]
        elif ("LOCATION ITEM NO" in upper or "设备/管道号" in compact) and not re.search(r"material|材质", compact, re.I):
            aliases_for_column += [
                "LOCATION ITEM NO. 设备/管道号",
                "Location(Equipment or Pipe) 安装位置（容器/管道）",
                "位号/管线号",
            ]
        elif ("FLUID" in upper or "介质" in compact or "媒介" in compact) and not re.search(r"VISCOSITY|DENSITY|粘度|黏度|密度", upper):
            aliases_for_column += ["FLUID 介质", "Fluid 介质", "MEDIUM 介质"]
        elif "VISCOSITY" in upper or "粘度" in compact or "黏度" in compact:
            aliases_for_column += [
                "VISCOSITY (cP) 粘度 (cP)",
                "Viscosity (cP) 粘度 (cP)",
                "VISC. (cP) 粘度",
            ]
        elif "DENSITY" in upper or "密度" in compact:
            aliases_for_column += [
                "DENSITY (kg/m3) 密度 (kg/m3)",
                "Density (kg/m3)密度 (kg/m3)",
                "DENS. 密度 (kg/m³)",
            ]
        elif "MATERIAL" in upper or "材质" in compact or re.fullmatch(r"MOC\.?", upper):
            aliases_for_column += ["MATERIAL 材质", "Material 材质", "材质"]
        elif re.fullmatch(r"NAME(?:\s*名称)?|名称|设备名称|EQUIPMENT NAME(?:\s*设备名称)?", upper):
            aliases_for_column += ["EQUIPMENT NAME 设备名称", "Name 名称", "名称"]
        elif "REMARK" in upper or "备注" in compact:
            aliases_for_column += ["REMARK 备注", "Remark 备注", "备注"]
        elif "DATA SHEET OR DWG" in upper:
            aliases_for_column += ["DATA SHEET OR DWG. NO. 数据表或图纸文件号"]
        aliases[column] = tuple(dict.fromkeys(aliases_for_column))
    return aliases


def parse_valve_workbook(path: str | Path) -> dict[str, Any]:
    """解析阀门工作簿；标签缺失只产生 ``null``，不会使 JSON 提取失败。"""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"找不到文件：{source}")

    cells = _read_cells(source)
    supplier, supplier_label = _find_field("供应商", cells)
    equipment_name, _ = _equipment_name_with_fallback(source, cells)
    document_name = _find_field("设备名称", cells)[0]
    details = _extract_tag_pid_pairs(cells)
    _apply_item_number_fallback(cells, details)
    connection_fallback = _connection_type_fallback(cells)
    if connection_fallback is not None:
        for detail in details:
            fields = detail.setdefault("字段", {})
            if _detail_connection_value(fields) is None:
                for alias in CONNECTION_FIELD_ALIASES:
                    fields[alias] = connection_fallback

    result = {
        "位号": _find_field("位号", cells)[0],
        "PID号": _find_field("PID号", cells)[0],
        # Document Name is the canonical equipment-name source when present.
        "设备名称": equipment_name,
        "文档名称": document_name,
        "设计温度": _find_field("设计温度", cells)[0],
        "设计压力": _find_field("设计压力", cells)[0],
        "接口尺寸": _extract_interfaces(cells),
        "供应商": supplier,
        "型号": _find_field("型号", cells, supplier_label)[0],
        "文件编号": _find_field("文件编号", cells)[0] or document_number_from_name(source.name),
        "关联明细": details,
    }
    evidence = {field: _public_design_evidence(_find_field(field, cells)[1], cells) for field in ('设计压力', '设计温度')}
    result['字段依据'] = {field: info for field, info in evidence.items() if info}
    issues = validate_design_fields(result, '公共参数', evidence)
    result['设计压力'] = normalize_pressure_value(
        result.get('设计压力'), (evidence.get('设计压力') or {}).get('unit')
    )
    result['设计温度'] = normalize_temperature_value(
        result.get('设计温度'), (evidence.get('设计温度') or {}).get('unit')
    )
    normalize_pressure_fields(result)
    normalize_temperature_fields(result)
    for issue in issues:
        issue['source_file'] = clean_upload_name(source.name)
        issue['labels'] = {}
        for field in ('设计压力', '设计温度'):
            _, label = _find_field(field, cells)
            if label:
                issue['labels'][field] = {'sheet': label.sheet, 'row': label.row + 1, 'column': label.column + 1}
    for detail in result['关联明细']:
        row_issues = validate_design_fields(detail['字段'], f"关联明细[{detail['序号'] - 1}]", detail.get('字段依据'))
        normalize_pressure_fields(detail['字段'])
        normalize_temperature_fields(detail['字段'])
        if row_issues:
            detail['字段校验'] = row_issues
            issues.extend(row_issues)
    if issues:
        result['字段校验'] = issues
    result["未找到"] = [field for field in STABLE_FIELDS if result[field] is None]
    normalize_pressure_audit(result.get("字段依据"))
    normalize_pressure_audit(result.get("字段校验"))
    for detail in result["关联明细"]:
        normalize_pressure_audit(detail.get("字段依据"))
        normalize_pressure_audit(detail.get("字段校验"))
        detail.pop("_source_sheet", None)
        detail.pop("_source_sheet_index", None)
    return standardize_brand_fields(result)
