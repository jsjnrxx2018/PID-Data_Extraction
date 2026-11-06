"""Regression tests for Document Name based equipment-name extraction."""

from pathlib import Path

from src import valve_parser


def test_document_name_below_label_is_equipment_name(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "sample.xls"
    source.write_bytes(b"placeholder")
    monkeypatch.setattr(
        valve_parser,
        "_read_cells",
        lambda path: [
            valve_parser.Cell("Frontpage", 0, 0, "Document Name"),
            valve_parser.Cell("Frontpage", 1, 0, "Y型过滤器_1.5''_100目"),
        ],
    )

    result = valve_parser.parse_valve_workbook(source)

    assert result["设备名称"] == "Y型过滤器_1.5''_100目"
    assert result["文档名称"] == "Y型过滤器_1.5''_100目"


def test_document_name_does_not_read_right_of_label(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "sample.xlsx"
    source.write_bytes(b"placeholder")
    monkeypatch.setattr(
        valve_parser,
        "_read_cells",
        lambda path: [
            valve_parser.Cell("Frontpage", 0, 0, "Document Name"),
            valve_parser.Cell("Frontpage", 0, 1, "Pressure Control Valve"),
        ],
    )

    result = valve_parser.parse_valve_workbook(source)

    assert result["设备名称"] is None


def test_document_name_ignores_status_in_same_row_and_uses_below_value(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "sample.xls"
    source.write_bytes(b"placeholder")
    monkeypatch.setattr(
        valve_parser,
        "_read_cells",
        lambda path: [
            valve_parser.Cell("Frontpage", 0, 0, "Document Name"),
            valve_parser.Cell("Frontpage", 0, 1, "Status"),
            valve_parser.Cell("Frontpage", 1, 0, "Y型过滤器_1.5''_100目"),
            valve_parser.Cell("Frontpage", 1, 1, "Draft"),
        ],
    )

    result = valve_parser.parse_valve_workbook(source)

    assert result["设备名称"] == "Y型过滤器_1.5''_100目"


def test_equipment_name_mapping_prefers_document_name() -> None:
    from src.equipment_list_writer import load_mapping, resolve_value_with_source

    mapping = load_mapping(Path(__file__).parents[1] / "rules" / "equipment-list-mapping.json")
    rule = mapping["columns"]["3"]
    value, source = resolve_value_with_source(
        rule,
        {
            "public": {"设备名称": "Y型过滤器_1.5''_100目", "文档名称": "Non-Control Component"},
            "detail": {"字段": {"Name 名称": "Fallback Name"}},
            "source_file": "source.xls",
        },
        sequence=1,
        column=3,
    )

    assert value == "Y型过滤器_1.5''_100目"
    assert source == "public.设备名称"
