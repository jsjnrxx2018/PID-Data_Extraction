"""Tests for brand library loading and supplier normalization."""

from __future__ import annotations

from pathlib import Path

from src import server
from src.brand_normalizer import load_brand_index, match_brand, standardize_brand_name

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "test_data_cleared"
PUBLIC_FIELDS = "\u516c\u5171\u53c2\u6570"
SUPPLIER = "\u4f9b\u5e94\u5546"
DETAIL_ROWS = "\u5173\u8054\u660e\u7ec6"
FIELD_GROUP = "\u5b57\u6bb5"


def test_brand_library_loads_json_and_txt_aliases() -> None:
    index = load_brand_index()

    assert len(index["alias_to_standard"]) > 200
    assert standardize_brand_name("Gemu") == "GEMU"
    assert standardize_brand_name("\u76d6\u7c73") == "GEMU"
    assert standardize_brand_name("CHEECK\u2010ALL") == "CHECK ALL"
    assert standardize_brand_name("Sani-matic.") == "Sanimatic"
    assert standardize_brand_name("\u4e0d\u5728\u54c1\u724c\u5e93") == "\u4e0d\u5728\u54c1\u724c\u5e93"


def test_brand_match_reports_standard_name_and_alias() -> None:
    match = match_brand("Manufacturer: gemu")

    assert match is not None
    assert match.standard_name == "GEMU"
    assert match.matched_alias in {"GEMU", "\u76d6\u7c73"}


def test_extracted_json_uses_standard_supplier_name() -> None:
    source = next(SOURCE_DIR.glob("PP24-0372-T-000284_*.xls"))

    extracted = server.extract_excel(source)

    assert extracted[PUBLIC_FIELDS][SUPPLIER] == "GEMU"


def test_extract_excel_uses_equipment_list_fallback_for_list_workbooks() -> None:
    source = SOURCE_DIR / "PP24-0372-T-000259_Ball Valve List.xls"

    extracted = server.extract_excel(source)

    assert extracted["\u6587\u4ef6\u4fe1\u606f"]["\u4f4d\u53f7\u8bb0\u5f55\u6570"] == 13
    assert len(extracted[DETAIL_ROWS]) == 13
    first_fields = extracted[DETAIL_ROWS][0][FIELD_GROUP]
    assert first_fields["EQUIPMENT NAME \u8bbe\u5907\u540d\u79f0"] == "Pneumatic Ball Valve"
    assert first_fields["Document No \u6570\u636e\u8868\u53f7"] == "PP24-0372-T-000303"
    assert first_fields["ITEM NO. \u7269\u6599\u7f16\u7801"] == "00VC0003739"
