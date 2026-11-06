from pathlib import Path

from openpyxl import Workbook

from excel_search import find_excel_files, load_keywords, search_excel_files


def test_excel_search_finds_keywords_recursively_and_reports_missing(tmp_path: Path) -> None:
    source = tmp_path / "project"
    nested = source / "00 收集的Excel"
    nested.mkdir(parents=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "List中英文"
    sheet["E9"] = "RFPU-AV013"
    workbook.save(nested / "valve.xlsx")
    (tmp_path / "keywords.txt").write_text("\ufeffRFPU-AV013\nMISSING\n", encoding="utf-8")

    files = find_excel_files(source)
    keywords = load_keywords(tmp_path / "keywords.txt")
    matches, missing, errors = search_excel_files(files, keywords)

    assert len(files) == 1
    assert matches == [
        {
            "keyword": "RFPU-AV013",
            "file": str(nested / "valve.xlsx"),
            "sheet": "List中英文",
            "cell": "E9",
            "content": "RFPU-AV013",
        }
    ]
    assert missing == ["MISSING"]
    assert errors == []


def test_excel_search_supports_xls(tmp_path: Path) -> None:
    import pytest

    xlwt = pytest.importorskip("xlwt")

    source = tmp_path / "source.xls"
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("清单")
    sheet.write(0, 0, "PP26-0086-T-000001")
    workbook.save(str(source))

    matches, missing, errors = search_excel_files([source], ["PP26-0086-T-000001"])

    assert matches[0]["sheet"] == "清单"
    assert matches[0]["cell"] == "A1"
    assert missing == []
    assert errors == []
