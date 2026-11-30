import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import model_fallback as fallback
from src.equipment_list_writer import DEFAULT_MAPPING, load_mapping, resolve_value_with_source
from src.valve_parser import Cell


def rule(column):
    return load_mapping(DEFAULT_MAPPING)["columns"][str(column)]


def test_misspelled_supplier_label_and_original_cell_value():
    cells = [Cell("Spec", 1, 0, "Manufactuer"), Cell("Spec", 1, 3, "GEMU")]
    result = fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"})
    assert result == ("GEMU", "scalar")


@pytest.mark.parametrize("value", [59, "59", "MODEL NO.\n型号", "ITEM NO.\n物料编码", "Electrical Connection 电气接口"])
def test_supplier_rejects_numeric_index_and_model_header(value):
    cells = [Cell("Spec", 1, 0, "Manufacturer"), Cell("Spec", 1, 3, value)]
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"}) is None


@pytest.mark.parametrize("heading", ["Electric Actuator 电动执行器", "Solenoid Valve 电磁阀"])
def test_accessory_supplier_and_model_are_not_equipment_values(heading):
    cells = [
        Cell("Spec", 11, 20, heading), Cell("Spec", 17, 20, "Manufacturer 生产厂商"),
        Cell("Spec", 17, 30, "FESTO"), Cell("Spec", 18, 20, "Model Number 型号"),
        Cell("Spec", 18, 30, "Accessory 123"), Cell("Spec", 42, 20, "Manufacturer 供应商"),
        Cell("Spec", 42, 30, "GEMU"),
    ]
    assert fallback._validated(cells, 1, 2, 17, rule(17), "AV001", {"av001"}) is None
    assert fallback._validated(cells, 3, 4, 18, rule(18), "AV001", {"av001"}) is None
    assert fallback._validated(cells, 5, 6, 17, rule(17), "AV001", {"av001"}) == ("GEMU", "scalar")


def test_model_supplier_requires_brand_match_even_on_equipment_row():
    cells = [Cell("List", 0, 1, "Manufacturer"), Cell("List", 2, 1, "N/A")]
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"}) is None
    cells.append(Cell("List", 2, 0, "AV001"))
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"}) is None


def test_model_in_untagged_multirow_summary_cannot_fill_equipment():
    cells = [
        Cell("Summary", 0, 8, "型号"),
        Cell("Summary", 1, 8, "5182507T0-GA"),
        Cell("Summary", 2, 8, "5182507T1-GA"),
        Cell("List", 1, 3, "MP13-FG501"),
    ]
    assert fallback._validated(cells, 0, 1, 18, rule(18), "MP13-FG501", {"mp13fg501"}) is None


def test_nearby_table_headers_cannot_fill_supplier():
    cells = [
        Cell("List", 0, 16, "Supply Information 供货信息"),
        Cell("List", 0, 20, "Remarks 备注"),
        Cell("List", 3, 1, "AV001"),
    ]
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"}) is None


@pytest.mark.parametrize(("column", "label", "value"), [
    (4, "EQUIPMENT DESCRIPTION / 设备描述", "PIPE NAME. / 管线号"),
    (3, "Pump Type 泵类型", 60),
    (3, "Type 阀门类型", "Angle Valve"),
    (3, "N/A", "PP24-0372-T-000315"),
    (5, "材质", "抛光"),
    (10, "End Connections 连接形式", 60),
    (10, "连接形式", "接口尺寸"),
    (6, "Fluid 介质", "Phase State / 相态"),
    (7, "VISC. (cP) 粘度", "DENS. 密度 (kg/m³)"),
    (12, "Size 尺寸", "ф170mm"),
    (20, "Item", "Motor and Gear Reducer 电机及减速机信息"),
])
def test_rejects_off_field_workbook_candidates(column, label, value):
    cells = [Cell("Spec", 1, 0, label), Cell("Spec", 1, 4, value)]
    assert fallback._validated(cells, 0, 1, column, rule(column), "AV001", {"av001"}) is None


@pytest.mark.parametrize("value", [
    "Connection Standard 接口标准", "连接标准", "ASME BPE", "DIN32676", "3/4 inch",
    "Flange 卡箍", "Connection Type 连接类型", "PN16",
])
def test_connection_type_rejects_standard_size_and_headings(value):
    cells = [Cell("Spec", 1, 0, "End Connections 连接方式"), Cell("Spec", 1, 4, value)]
    assert fallback._validated(cells, 0, 1, 10, rule(10), "AV001", {"av001"}) is None


@pytest.mark.parametrize("value", ["Butt Weld 对焊", "Tri-Clamp", "卡式", "Socket Welded", "Male thread/ Female thread"])
def test_connection_type_accepts_explicit_physical_forms(value):
    cells = [Cell("Spec", 1, 0, "End Connections 连接方式"), Cell("Spec", 1, 4, value)]
    assert fallback._validated(cells, 0, 1, 10, rule(10), "AV001", {"av001"}) == (value, "scalar")


def test_connection_type_requires_a_connection_form_label():
    cells = [Cell("Spec", 1, 0, "Connection Standard 接口标准"), Cell("Spec", 1, 4, "Tri-Clamp")]
    assert fallback._validated(cells, 0, 1, 10, rule(10), "AV001", {"av001"}) is None


def test_equipment_description_retains_rule_only():
    assert 4 not in fallback.HINTS
    cells = [Cell("Spec", 1, 0, "Equipment Description"), Cell("Spec", 1, 4, "Pressure control valve")]
    assert fallback._validated(cells, 0, 1, 4, rule(4), "AV001", {"av001"}) is None


def test_model_scope_uses_matching_rule_column_and_never_job_number():
    cells = [
        Cell("Frontpage", 1, 0, "Job Number"), Cell("Frontpage", 1, 1, "SMP24-M-31073"),
        Cell("List", 0, 0, "Tag No."), Cell("List", 0, 1, "PID No."),
        Cell("List", 0, 2, "MODEL NO. 型号"), Cell("List", 1, 0, "AV001"),
        Cell("List", 1, 1, "PID-A"), Cell("List", 1, 2, "V-100"),
        Cell("List", 2, 0, "AV002"), Cell("List", 2, 1, "PID-B"), Cell("List", 2, 2, "V-200"),
    ]
    tags = {"av001": {"PID-A"}, "av002": {"PID-B"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, _ = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert {c["value"] for c in json.loads(prompt)["candidate_pairs"]} == {"V-100"}
    assert fallback._validated(cells, 0, 1, 18, rule(18), "AV001", set(tags)) is None


def test_model_without_field_evidence_does_not_broadcast_workbook_value():
    cells = [Cell("Frontpage", 1, 0, "Model No."), Cell("Frontpage", 1, 1, "SMP24-M-31073")]
    tags = {"av001": {"PID-A"}, "av002": {"PID-B"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, labels = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert not labels
    assert json.loads(prompt)["candidate_pairs"] == []


@pytest.mark.parametrize(("column", "labels", "values"), [
    (18, ["MODEL NO. 型号", "Model Number"], ["P-100", "P100"]),
    (20, ["Item No.", "Material Code"], ["XL2480742AA0001", "XL2480742AA0002"]),
])
def test_different_identifier_aliases_with_different_values_are_not_sent(column, labels, values):
    cells = [
        Cell("Spec", 1, 0, labels[0]), Cell("Spec", 1, 2, values[0]),
        Cell("Spec", 2, 0, labels[1]), Cell("Spec", 2, 2, values[1]),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {column: rule(column)}, tags)
    prompt, _, accepted = fallback._context(cells, column, rule(column), "AV001", "test", set(tags), regions)
    data = json.loads(prompt)
    assert not accepted and not data["candidate_pairs"]
    assert {x["value"] for x in data["conflicting_identifier_sources"]} == set(values)


def test_identifier_conflict_is_found_outside_model_shortlist():
    cells = [cell for row in range(6) for cell in (
        Cell("Spec", row, 0, "MODEL NO. 型号"), Cell("Spec", row, 3, "V-100" if row < 5 else "V-200")
    )]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, accepted = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert not accepted
    assert {x["value"] for x in json.loads(prompt)["conflicting_identifier_sources"]} == {"V-100", "V-200"}


def test_identifier_identically_repeated_values_can_still_be_used():
    cells = [
        Cell("Spec", 1, 0, "Item No."), Cell("Spec", 1, 2, "XL2480742AA0001"),
        Cell("Spec", 2, 0, "Material Code"), Cell("Spec", 2, 2, "XL2480742AA0001"),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {20: rule(20)}, tags)
    prompt, _, _ = fallback._context(cells, 20, rule(20), "AV001", "test", set(tags), regions)
    assert {x["value"] for x in json.loads(prompt)["candidate_pairs"]} == {"XL2480742AA0001"}


def test_remarks_still_search_across_unanchored_sheets():
    cells = [Cell("Notes", 1, 0, "NOTE"), Cell("Notes", 1, 1, "Drive excluded from scope")]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {}, tags)
    prompt, _, _ = fallback._context(cells, 21, rule(21), "AV001", "test", set(tags), regions)
    assert {c["value"] for c in json.loads(prompt)["candidate_pairs"]} == {"Drive excluded from scope"}


@pytest.mark.parametrize(("label", "expected"), [
    ("Modle Number", (18, "model number")),
    ("Mdl Number", (18, "model number")),
    ("Matril Code", (20, "material code")),
    ("Connetion Type", (10, "connection type")),
    ("Connetion Type 连接类型", (10, "connection type")),
    ("Desgin Pressure kPa", (15, "design pressure")),
    ("Desgin Pressure 设计温度", None),
    ("Connetion Type 接口标准", None),
    ("Job Number", None),
    ("Desgn Presure", None),
])
def test_bounded_english_label_correction(label, expected):
    assert fallback._label_typo(label) == expected


def test_typo_correction_is_limited_to_verified_sheet_or_device_table():
    cells = [
        Cell("Notes", 0, 0, "Mdl Number"), Cell("Notes", 0, 3, "OTHER-100"),
        Cell("List", 0, 0, "Tag No."), Cell("List", 0, 1, "PID No."),
        Cell("List", 0, 2, "Mdl Number"), Cell("List", 5, 0, "AV001"),
        Cell("List", 5, 1, "PID-A"), Cell("List", 5, 2, "V-100"),
        Cell("List", 6, 0, "AV002"), Cell("List", 6, 1, "PID-B"), Cell("List", 6, 2, "V-200"),
    ]
    tags = {"av001": {"PID-A"}, "av002": {"PID-B"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, labels = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert labels
    assert {c["value"] for c in json.loads(prompt)["candidate_pairs"]} == {"V-100"}


def test_adjacent_misspelled_field_label_is_not_a_supplier_value():
    cells = [
        Cell("DataSheet", 42, 20, "Manufcturer", column_span=10),
        Cell("DataSheet", 42, 30, "GEMU"),
        Cell("DataSheet", 43, 20, "Mdl Number"),
        Cell("DataSheet", 43, 30, "VR12"),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {17: rule(17)}, tags)
    prompt, _, labels = fallback._context(cells, 17, rule(17), "AV001", "test", set(tags), regions)
    assert labels
    assert {x["value"] for x in json.loads(prompt)["candidate_pairs"]} == {"GEMU"}


def test_generic_sheet_name_can_use_a_real_datasheet_title_as_evidence():
    cells = [
        Cell("Sheet1", 0, 0, "DATASHEET\nMetering Pump"),
        Cell("Sheet1", 6, 2, "Design Presure"),
        Cell("Sheet1", 6, 12, "5barg"),
        Cell("Notes", 0, 0, "Design Presure"),
        Cell("Notes", 0, 1, "9barg"),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {15: rule(15)}, tags)
    prompt, _, _ = fallback._context(cells, 15, rule(15), "AV001", "test", set(tags), regions)
    assert {x["value"] for x in json.loads(prompt)["candidate_pairs"]} == {"5barg"}


def test_rule_engine_does_not_use_motor_supplier_or_model_for_equipment():
    from src.valve_parser import _score_field
    assert not _score_field("供应商", Cell("Sheet1", 7, 20, "Motor vendor 电机厂家"))
    assert not _score_field("型号", Cell("Sheet1", 8, 20, "Motor Type 电机型号"))
    assert not _score_field("供应商", Cell("Sheet1", 20, 20, "Gear Box Supplier 减速机厂家"))
    assert _score_field("供应商", Cell("Sheet1", 44, 20, "Manufacturer 供应商"))


def test_misspelled_model_uses_value_on_the_right_before_nearby_document_label():
    cells = [
        Cell("Sheet1", 0, 0, "DATASHEET"),
        Cell("Sheet1", 45, 20, "Model Numbr", column_span=10),
        Cell("Sheet1", 45, 30, "DM3D3AB"),
        Cell("Sheet1", 48, 20, "Cutsheet Document Number 样本文件号"),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, _ = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert {x["value"] for x in json.loads(prompt)["candidate_pairs"]} == {"DM3D3AB"}


@pytest.mark.parametrize("include_pulsafeeder", [False, True])
def test_supplier_candidate_must_match_company_json(tmp_path, monkeypatch, include_pulsafeeder):
    from functools import partial

    from src import brand_normalizer

    brands = [{"中文名": "盖米", "英文名": "Gemu", "简称": "GEMU"}]
    if include_pulsafeeder:
        brands.append({"英文名": "Pulsafeeder", "简称": "Pulsafeeder"})
    path = tmp_path / "brands.json"
    path.write_text(json.dumps(brands), encoding="utf-8")
    monkeypatch.setattr(brand_normalizer, "match_company_brand_exact",
                        partial(brand_normalizer.match_company_brand_exact, path=path))

    cells = [Cell("DataSheet", 1, 0, "Manufcturer"), Cell("DataSheet", 1, 3, "Pulsafeeder"),
             Cell("DataSheet", 4, 0, "Supplier"), Cell("DataSheet", 4, 3, "盖米")]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {17: rule(17)}, tags)
    prompt, _, labels = fallback._context(cells, 17, rule(17), "AV001", "test", set(tags), regions)
    data = json.loads(prompt)
    pulsafeeder = fallback._validated(cells, 0, 1, 17, rule(17), "AV001", set(tags))
    if include_pulsafeeder:
        assert pulsafeeder == ("Pulsafeeder", "scalar")
        assert not labels
        assert not data["candidate_pairs"]
        assert {source["value"] for source in data["conflicting_identifier_sources"]} == {"Pulsafeeder", "GEMU"}
    else:
        assert pulsafeeder is None
        assert labels
        assert {candidate["value"] for candidate in data["candidate_pairs"]} == {"盖米"}
        assert not data["conflicting_identifier_sources"]
    assert fallback._validated(cells, 2, 3, 17, rule(17), "AV001", set(tags)) == ("GEMU", "scalar")


def test_company_match_uses_explicit_aliases_and_rejects_collisions(tmp_path):
    from src.brand_normalizer import match_company_brand_exact

    path = tmp_path / "brands.json"
    path.write_text(json.dumps([
        {"中文名": "盖米", "英文名": "Gemu", "简称": "GEMU"},
        {"中文名": "别名相同", "英文名": "Acme One", "简称": "ACME1"},
        {"中文名": "别名相同", "英文名": "Acme Two", "简称": "ACME2"},
    ]), encoding="utf-8")
    assert match_company_brand_exact(" gEmU ", path) == "GEMU"
    assert match_company_brand_exact("盖米", path) == "GEMU"
    assert match_company_brand_exact("GEMU Other", path) is None
    assert match_company_brand_exact("别名相同", path) is None


def test_document_number_requires_an_equipment_match_for_multi_equipment_workbook():
    cells = [Cell("Cover", 1, 0, "Data Sheet No."), Cell("Cover", 1, 4, "PP24-0372-T-000282")]
    assert fallback._validated(cells, 0, 1, 19, rule(19), "AV001", {"av001", "av002"}) is None


def test_untagged_material_requires_shared_label_in_multi_equipment_workbook():
    cells = [Cell("Spec", 1, 0, "Material 材质"), Cell("Spec", 1, 4, "316L")]
    tags = {"av001", "av002"}
    assert fallback._validated(cells, 0, 1, 5, rule(5), "AV001", tags) is None
    cells[0] = Cell("Spec", 1, 0, "Common Material 共用材质")
    assert fallback._validated(cells, 0, 1, 5, rule(5), "AV001", tags) == ("316L", "scalar")


def test_ambiguous_tag_with_two_pid_numbers_is_not_sent_to_model(tmp_path, monkeypatch):
    from openpyxl import Workbook

    path = tmp_path / "records.xlsx"
    Workbook().save(path)
    settings = SimpleNamespace(model_fallback_enabled=True, model_fallback_model="test",
                               model_fallback_file_timeout=10, model_fallback_max_requests=24)
    monkeypatch.setattr(fallback, "Config", lambda: settings)
    monkeypatch.setattr(fallback, "_available", lambda cfg: True)
    monkeypatch.setattr(fallback, "ROOT", tmp_path)
    def unexpected_context(*args):
        pytest.fail("An ambiguous tag reached candidate generation")
    monkeypatch.setattr(fallback, "_context", unexpected_context)
    extracted = {"关联明细": [{"位号": "AV001", "PID号": pid, "字段": {}} for pid in ("PID-A", "PID-B")]}
    assert fallback.supplement_missing_fields(path, extracted) == extracted


def test_model_context_drops_conflicting_values_with_equivalent_labels():
    cells = [
        Cell("Spec", 0, 0, "Model NO. 型号"), Cell("Spec", 0, 3, "UNIT-A"),
        Cell("Spec", 1, 0, "MODEL NO. 型号"), Cell("Spec", 1, 3, "UNIT-B"),
    ]
    tags = {"av001": {"PID-A"}}
    regions = fallback._rule_regions(cells, {18: rule(18)}, tags)
    prompt, _, labels = fallback._context(cells, 18, rule(18), "AV001", "test", set(tags), regions)
    assert not labels
    assert json.loads(prompt)["candidate_pairs"] == []


def test_nested_viscosity_coefficient_header_is_not_dynamic_viscosity():
    cells = [
        Cell("List", 0, 1, "Viscosity (cP) 粘度"),
        Cell("List", 1, 1, "Viscosity Consistency Index (K) / 稠度系数"),
        Cell("List", 3, 0, "AV001"), Cell("List", 3, 1, "~0.01"),
    ]
    assert fallback._validated(cells, 0, 3, 7, rule(7), "AV001", {"av001"}) is None


@pytest.mark.parametrize("unit,raw", [("Pa", 250000), ("kPa", 250)])
def test_model_pressure_candidate_uses_unit_scale(unit, raw):
    cells = [Cell("Spec", 1, 0, f"Design Pressure {unit}"), Cell("Spec", 1, 4, raw)]
    assert fallback._validated(cells, 0, 1, 15, rule(15), "AV001", {"av001"}) == ("0.25", "scalar")


@pytest.mark.parametrize("label,value,column", [
    ("Design Pressure MPa", 0.6, 15),
    ("Operating Pressure barg", "6", 13),
    ("Operating Temperature °C", 120, 14),
    ("Design Temperature °C", 150, 16),
])
def test_measurements_use_existing_unit_normalization(label, value, column):
    cells = [Cell("Spec", 1, 0, label), Cell("Spec", 1, 4, value)]
    checked = fallback._validated(cells, 0, 1, column, rule(column), "AV001", {"av001"})
    assert checked is not None
    if column == 13:
        assert str(checked[0]) == "0.6"


@pytest.mark.parametrize("label,value,column", [
    ("Operating Pressure MPa", 0.6, 15),
    ("Design Pressure MPa", 0.6, 13),
    ("Design Pressure", 0.6, 15),
    ("Design Temperature °F", 200, 16),
    ("Design Pressure MPa", "PTFE", 15),
])
def test_measurement_ambiguity_is_rejected(label, value, column):
    cells = [Cell("Spec", 1, 0, label), Cell("Spec", 1, 4, value)]
    assert fallback._validated(cells, 0, 1, column, rule(column), "AV001", {"av001"}) is None


def test_another_equipment_row_is_rejected():
    cells = [Cell("List", 0, 1, "Manufactuer"), Cell("List", 2, 1, "GEMU"),
             Cell("List", 2, 0, "AV002")]
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001", "av002"}) is None


def test_matching_equipment_row_is_accepted():
    cells = [Cell("List", 0, 1, "Manufactuer"), Cell("List", 2, 1, "GEMU"),
             Cell("List", 2, 0, "AV001")]
    assert fallback._validated(cells, 0, 1, 17, rule(17), "AV001", {"av001"}) == ("GEMU", "row")


def test_separate_pressure_unit_cell():
    cells = [Cell("Spec", 1, 0, "Design Pressure"), Cell("Spec", 1, 4, 6),
             Cell("Spec", 1, 5, "barg")]
    checked = fallback._validated(cells, 0, 1, 15, rule(15), "AV001", {"av001"})
    assert str(checked[0]) == "0.6"


@pytest.mark.parametrize("existing", ["N/A", "TLV", 0, False])
def test_rules_preserve_existing_values(existing):
    detail = {"字段": {"厂家名称": existing},
              "_model_fallback_columns": {"17": {"value": "GEMU", "source": "model_cell:Spec!D2"}}}
    value, source = resolve_value_with_source(rule(17), {"detail": detail, "public": {}}, 1, 17)
    assert value == existing
    assert not source.startswith("model_cell")


def test_missing_rule_uses_validated_fallback():
    detail = {"字段": {}, "_model_fallback_columns": {"17": {"value": "GEMU", "source": "model_cell:Spec!D2"}}}
    assert resolve_value_with_source(rule(17), {"detail": detail, "public": {}}, 1, 17) == ("GEMU", "model_cell:Spec!D2")


def test_service_failure_preserves_rules(monkeypatch):
    monkeypatch.setattr(fallback, "Config", lambda: SimpleNamespace(model_fallback_enabled=True))
    monkeypatch.setattr(fallback, "_available", lambda cfg: False)
    extracted = {"关联明细": [{"位号": "AV001", "字段": {"厂家名称": "TLV"}}]}
    assert fallback.supplement_missing_fields(Path("missing.xls"), extracted) is extracted


def test_abstention_does_not_skip_later_equipment_rows(tmp_path, monkeypatch):
    from openpyxl import Workbook

    path = tmp_path / "list.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "List"
    sheet.append(["Tag No.", "Manufactuer"])
    sheet.append(["AV001", "TLV"])
    sheet.append(["AV002", "GEMU"])
    workbook.save(path)
    settings = SimpleNamespace(
        model_fallback_enabled=True, model_fallback_model="test",
        model_fallback_file_timeout=10, model_fallback_max_requests=24,
    )
    monkeypatch.setattr(fallback, "Config", lambda: settings)
    monkeypatch.setattr(fallback, "ROOT", tmp_path)
    monkeypatch.setattr(fallback, "_available", lambda cfg: True)
    monkeypatch.setattr(fallback, "HINTS", {17: fallback.HINTS[17]})
    visited_tags = []

    def locate(cfg, prompt):
        context = json.loads(prompt)
        tag = context["equipment_tag"]
        visited_tags.append(tag)
        if tag == "AV001":
            return {"label_id": None, "value_id": None}, False
        candidate = next(pair for pair in context["candidate_pairs"] if pair["value"] == "GEMU")
        return {key: candidate[key] for key in ("label_id", "value_id")}, False

    monkeypatch.setattr(fallback, "_locate", locate)
    details = [{"位号": tag, "PID号": "PID-001", "字段": {}} for tag in ("AV001", "AV002")]
    fallback.supplement_missing_fields(path, {"关联明细": details})
    assert visited_tags == ["AV001", "AV002"]
    assert "_model_fallback_columns" not in details[0]
    assert details[1]["_model_fallback_columns"]["17"] == {"value": "GEMU", "source": "model_cell:List!B3"}


def test_real_cells_merge_and_json_excel_share_result(tmp_path, monkeypatch):
    from openpyxl import Workbook
    from src.json_documents import _equipment_rows_from_extracted
    workbook = Workbook()
    workbook.active.title = "Spec"
    workbook.active["A2"] = "Manufactuer"
    workbook.active["D2"] = "GEMU"
    path = tmp_path / "spec.xlsx"
    workbook.save(path)
    settings = SimpleNamespace(
        model_fallback_enabled=True, model_fallback_model="test",
        model_fallback_file_timeout=10, model_fallback_max_requests=24,
    )
    monkeypatch.setattr(fallback, "Config", lambda: settings)
    monkeypatch.setattr(fallback, "ROOT", tmp_path)
    monkeypatch.setattr(fallback, "_available", lambda cfg: True)
    def locate(cfg, prompt):
        context = json.loads(prompt)
        if "SUPPLIER" not in context["target_field"]:
            return {"label_id": None, "value_id": None}, False
        ids = {c["text"]: c["id"] for c in context["cells"]}
        return {"label_id": ids["Manufactuer"], "value_id": ids["GEMU"]}, False
    monkeypatch.setattr(fallback, "_locate", locate)
    extracted = {"关联明细": [{"位号": "AV001", "PID号": "PID-001", "字段": {}}], "公共参数": {}}
    fallback.supplement_missing_fields(path, extracted)
    detail = extracted["关联明细"][0]
    value, source = resolve_value_with_source(rule(17), {"detail": detail, "public": {}}, 1, 17)
    rows = _equipment_rows_from_extracted("demo", "spec.xlsx", extracted)
    assert value == "GEMU"
    assert source == "model_cell:Spec!D2"
    assert rows[0]["equipment_list_fields"][rule(17)["name"]] == value
    assert "_model_fallback_columns" not in json.dumps(rows)
    assert list((tmp_path / "logs/model-fallback").glob("*.json"))
