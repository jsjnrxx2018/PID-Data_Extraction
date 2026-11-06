"""按固定坐标从 Excel 提取字段和值，不依赖颜色或字段名称。"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable


OOXML_SUFFIXES = {".xlsx", ".xlsm"}
COORDINATE_PATTERN = re.compile(r"\$?([A-Za-z]+)\$?(\d+)")


def normalize_value(value: Any) -> Any:
    """保留原始类型，同时清理文本和整数型浮点数。"""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def parse_excel_coordinate(coordinate: str) -> tuple[int, int]:
    """把 A1 坐标转换为 0-based 的行、列索引。"""
    match = COORDINATE_PATTERN.fullmatch(coordinate.strip())
    if not match:
        raise ValueError(f"无效 Excel 坐标：{coordinate}")

    letters, row_text = match.groups()
    row = int(row_text) - 1
    if row < 0:
        raise ValueError(f"无效 Excel 坐标：{coordinate}")

    column = 0
    for letter in letters.upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    return row, column - 1


def write_json(output_file: Path, data: dict[str, Any]) -> None:
    """原子写入 UTF-8 JSON。"""
    output_file = Path(output_file)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=output_file.parent, delete=False
    ) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        temporary_path = Path(file.name)
    os.replace(temporary_path, output_file)


def load_coordinate_rules(rules_file: Path) -> list[dict[str, str]]:
    """读取并校验 `sheet + field_cell + value_cell` 规则。"""
    try:
        rules = json.loads(Path(rules_file).read_text(encoding="utf-8"))["rules"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise ValueError(f"无法读取坐标规则文件：{rules_file}") from error

    if not isinstance(rules, list):
        raise ValueError("坐标规则中的 rules 必须是列表")

    semantic_keys = set()
    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            raise ValueError(f"第 {index} 条坐标规则必须是对象")
        for key in ("sheet", "field_cell", "value_cell"):
            if not isinstance(rule.get(key), str):
                raise ValueError(f"第 {index} 条坐标规则必须包含 {key} 字符串")
        if "key" in rule:
            semantic_key = rule["key"]
            if not isinstance(semantic_key, str) or not semantic_key.strip():
                raise ValueError(f"第 {index} 条坐标规则中的 key 必须是非空字符串")
            if semantic_key != semantic_key.strip():
                raise ValueError(f"第 {index} 条坐标规则中的 key 不能包含首尾空白")
            if semantic_key in semantic_keys:
                raise ValueError(f"坐标规则中的语义 key 重复：{semantic_key}")
            semantic_keys.add(semantic_key)
        parse_excel_coordinate(rule["field_cell"])
        parse_excel_coordinate(rule["value_cell"])
    return rules


def build_merged_map_openpyxl(sheet) -> dict[tuple[int, int], tuple[int, int]]:
    """映射合并区域中的所有单元格到其左上角锚点。"""
    merged_map = {}
    for merged_range in sheet.merged_cells.ranges:
        min_col, min_row, max_col, max_row = merged_range.bounds
        for row in range(min_row, max_row + 1):
            for col in range(min_col, max_col + 1):
                merged_map[(row, col)] = (min_row, min_col)
    return merged_map


def build_merged_map_xlrd(sheet) -> dict[tuple[int, int], tuple[int, int]]:
    """映射 xls 合并区域中的所有单元格到其左上角锚点。"""
    merged_map = {}
    for row_low, row_high, col_low, col_high in sheet.merged_cells:
        for row in range(row_low, row_high):
            for col in range(col_low, col_high):
                merged_map[(row, col)] = (row_low, col_low)
    return merged_map


def extract_ooxml_pairs(
    input_file: Path, rules: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    from openpyxl import load_workbook

    workbook = load_workbook(input_file, data_only=True)
    merged_maps = {}

    def value_at(sheet_name: str, coordinate: str) -> Any:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"工作表不存在：{sheet_name}")
        sheet = workbook[sheet_name]
        merged_map = merged_maps.setdefault(sheet_name, build_merged_map_openpyxl(sheet))
        row, col = parse_excel_coordinate(coordinate)
        anchor_row, anchor_col = merged_map.get((row + 1, col + 1), (row + 1, col + 1))
        return normalize_value(sheet.cell(anchor_row, anchor_col).value)

    return records_from_rules(rules, value_at)


def extract_xls_pairs(
    input_file: Path, rules: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    import xlrd

    workbook = xlrd.open_workbook(str(input_file), formatting_info=True)
    merged_maps = {}

    def value_at(sheet_name: str, coordinate: str) -> Any:
        try:
            sheet = workbook.sheet_by_name(sheet_name)
        except xlrd.biffh.XLRDError as error:
            raise ValueError(f"工作表不存在：{sheet_name}") from error
        row, col = parse_excel_coordinate(coordinate)
        if row >= sheet.nrows or col >= sheet.ncols:
            raise ValueError(f"坐标超出工作表范围：{sheet_name}!{coordinate}")
        anchor_row, anchor_col = merged_maps.setdefault(
            sheet_name, build_merged_map_xlrd(sheet)
        ).get((row, col), (row, col))
        return normalize_value(sheet.cell(anchor_row, anchor_col).value)

    return records_from_rules(rules, value_at)


def records_from_rules(
    rules: list[dict[str, str]],
    value_at: Callable[[str, str], Any],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """按规则顺序读取字段坐标和值坐标，并提取具名语义字段。"""
    records = []
    fields = {}
    for rule in rules:
        record = {
            "sheet": rule["sheet"],
            "field_cell": rule["field_cell"],
            "field_name": value_at(rule["sheet"], rule["field_cell"]),
            "value_cell": rule["value_cell"],
            "value": value_at(rule["sheet"], rule["value_cell"]),
        }
        records.append(record)

        key = rule.get("key")
        if key == "tag_no":
            label = record["field_name"]
            if not isinstance(label, str) or not re.search(
                r"\btag\s*no\.?(?!\w)|位号", label, flags=re.IGNORECASE
            ):
                raise ValueError(
                    f"tag_no 字段标签不匹配：{rule['sheet']}!{rule['field_cell']}={label!r}"
                )
        if key:
            fields[key] = {
                "label": record["field_name"],
                "value": record["value"],
                "sheet": record["sheet"],
                "field_cell": record["field_cell"],
                "value_cell": record["value_cell"],
            }
    return records, fields


def extract_by_rules(input_file: Path, rules_file: Path) -> dict[str, Any]:
    """按规则读取 Excel，不检查颜色、不搜索字段名。"""
    input_file = Path(input_file)
    if not input_file.exists():
        raise FileNotFoundError(f"找不到文件：{input_file}")

    rules = load_coordinate_rules(rules_file)
    suffix = input_file.suffix.lower()
    if suffix in OOXML_SUFFIXES:
        records, fields = extract_ooxml_pairs(input_file, rules)
    elif suffix == ".xls":
        records, fields = extract_xls_pairs(input_file, rules)
    else:
        raise ValueError(f"暂不支持该文件格式：{suffix}，仅支持 .xls、.xlsx、.xlsm")

    return {
        "source_file": input_file.name,
        "record_count": len(records),
        "records": records,
        "fields": fields,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="按固定坐标从 Excel 提取字段和值")
    parser.add_argument("input_file", help="需要提取的 Excel 文件")
    parser.add_argument("--rules", required=True, help="坐标规则 JSON 文件")
    parser.add_argument("-o", "--output", help="结果 JSON 路径")
    args = parser.parse_args()

    input_file = Path(args.input_file)
    output_file = Path(args.output) if args.output else input_file.with_name(
        f"{input_file.stem}_coordinate_extracted.json"
    )
    write_json(output_file, extract_by_rules(input_file, Path(args.rules)))
    print(f"坐标提取完成：{output_file.resolve()}")


if __name__ == "__main__":
    main()
