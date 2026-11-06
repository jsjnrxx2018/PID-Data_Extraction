#!/usr/bin/env python3
"""Recursively search Excel cells for one or more keywords.

Usage::

    .conda/bin/python excel_search.py <excel-directory> <keywords.txt>

The command is intentionally independent from the web service.  It is useful
for quickly locating a tag, PID number, document number, or other value in a
local project directory.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Iterable


EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm"}


def load_keywords(path: Path) -> list[str]:
    """Load one non-empty search keyword per line, preserving input order."""
    keywords: list[str] = []
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        keyword = line.strip()
        if not keyword or keyword in seen:
            continue
        keywords.append(keyword)
        seen.add(keyword)
    return keywords


def find_excel_files(source: Path) -> list[Path]:
    """Return Excel files recursively, or the single file supplied by user."""
    if source.is_file():
        return [source] if source.suffix.lower() in EXCEL_SUFFIXES else []
    if not source.is_dir():
        raise FileNotFoundError(f"扫描路径不存在：{source}")
    return sorted(
        (
            path
            for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in EXCEL_SUFFIXES
        ),
        key=lambda path: str(path).casefold(),
    )


def _clean_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def iter_sheet_cells(path: Path) -> Iterable[tuple[str, str, str]]:
    """Yield ``(sheet_name, cell_address, display_value)`` for non-empty cells."""
    if path.suffix.lower() == ".xls":
        import xlrd

        workbook = xlrd.open_workbook(str(path), formatting_info=False)
        for sheet in workbook.sheets():
            for row in range(sheet.nrows):
                for column in range(sheet.ncols):
                    value = _clean_value(sheet.cell_value(row, column))
                    if value:
                        yield sheet.name, f"{_column_name(column + 1)}{row + 1}", value
        return

    from openpyxl import load_workbook

    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    value = _clean_value(cell.value)
                    if value:
                        yield sheet.title, cell.coordinate, value
    finally:
        workbook.close()


def _column_name(column: int) -> str:
    result = ""
    while column:
        column, remainder = divmod(column - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


def search_excel_files(files: Iterable[Path], keywords: Iterable[str]) -> tuple[list[dict[str, str]], list[str], list[dict[str, str]]]:
    """Search all cells and return matches, missing keywords, and read errors."""
    keyword_list = list(keywords)
    matches: list[dict[str, str]] = []
    found: set[str] = set()
    errors: list[dict[str, str]] = []

    for path in files:
        try:
            cells = iter_sheet_cells(path)
            for sheet, coordinate, content in cells:
                folded_content = content.casefold()
                for keyword in keyword_list:
                    if keyword.casefold() in folded_content:
                        matches.append(
                            {
                                "keyword": keyword,
                                "file": str(path),
                                "sheet": sheet,
                                "cell": coordinate,
                                "content": content,
                            }
                        )
                        found.add(keyword)
        except Exception as error:  # keep the directory scan going
            errors.append({"file": str(path), "error": str(error)})

    missing = [keyword for keyword in keyword_list if keyword not in found]
    return matches, missing, errors


def print_report(source: Path, files: list[Path], keywords: list[str], matches: list[dict[str, str]], missing: list[str], errors: list[dict[str, str]]) -> None:
    line = "=" * 80
    print(f"\n{line}")
    print(f"扫描目录：{source}")
    print(f"关键词数量：{len(keywords)}")
    print(f"Excel 文件数量：{len(files)}")
    print(f"{line}\n")
    print("待搜索编号：")
    for keyword in keywords:
        print(f"  {keyword}")
    print(f"\n{line}")

    for index, path in enumerate(files, start=1):
        print(f"正在扫描 {index}/{len(files)}：{path.name}")
    print(f"\n{line}\n详细搜索结果\n{line}")

    for match in matches:
        print("\n" + "-" * 80)
        print(f"搜索编号： {match['keyword']}")
        print(f"文件： {match['file']}")
        print(f"Sheet： {match['sheet']}")
        print(f"位置： {match['cell']}")
        print(f"内容： {match['content']}")

    print(f"\n{line}\n搜索结果汇总\n{line}")
    for keyword in keywords:
        count = sum(match["keyword"] == keyword for match in matches)
        status = "找到" if count else "未找到"
        print(f"[{status}]   {keyword:<20} {count} 条")

    print(f"\n{line}\n未找到的编号 ({len(missing)} 个)\n{line}")
    if missing:
        for keyword in missing:
            print(keyword)
    else:
        print("全部编号均已找到。")

    if errors:
        print(f"\n{line}\n读取失败文件 ({len(errors)} 个)\n{line}")
        for item in errors:
            print(f"文件：{item['file']}\n原因：{item['error']}\n")

    matched_keywords = len(keywords) - len(missing)
    print(
        f"\n搜索完成：共扫描 {len(files)} 个 Excel，找到 {len(matches)} 条匹配记录，"
        f"{matched_keywords}/{len(keywords)} 个编号有匹配。"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="递归搜索 Excel 文件中的关键词")
    parser.add_argument("source", type=Path, help="Excel 文件或待递归扫描的目录")
    parser.add_argument("keywords", type=Path, help="关键词文件，每行一个关键词")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    keywords = load_keywords(args.keywords)
    if not keywords:
        raise SystemExit("关键词文件为空，没有可搜索的关键词。")
    files = find_excel_files(args.source)
    matches, missing, errors = search_excel_files(files, keywords)
    print_report(args.source, files, keywords, matches, missing, errors)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
