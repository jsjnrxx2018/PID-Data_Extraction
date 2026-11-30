"""Conservative field validation shared by extraction and export."""
import re
from decimal import Decimal, InvalidOperation


def is_missing_measurement(value):
    if value is None:
        return True
    return isinstance(value, str) and (
        not value.strip() or bool(re.fullmatch(r"n\s*[/.]?\s*a\.?|-{1,2}|不适用", value.strip(), re.I))
    )


def join_value_unit(value, unit):
    """Missing markers are not units; preserve zero and the source value type."""
    if is_missing_measurement(value):
        if value is None or not str(value).strip():
            return None
        text = value.strip()
        return 'N/A' if re.fullmatch(r'n\s*[/.]?\s*a\.?', text, re.I) else text
    if is_missing_measurement(unit):
        return value
    return f'{value} {str(unit).strip()}'


def clean_upload_name(name):
    return re.sub(r"^(?:[0-9a-f]{12,32}|\d{3,})_(?=.+)", "", str(name), flags=re.I)


def document_number_from_name(name):
    match = re.match(r"([A-Z]{2}\d{2}-\d{4}-[A-Z]-\d+)(?:_|\.|$)", clean_upload_name(name), re.I)
    return match.group(1) if match else None


def invalid_metadata(value):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return bool(re.fullmatch(
        r"(?:equipment\s+(?:name|description)(?:\s*(?:设备名称|设备描述))?|"
        r"document\s*(?:name|no\.?|number)|approved by(?:\s*审核)?|"
        r"reviewed by(?:\s*校核)?|issued by(?:\s*设计)?|qa review by|"
        r"(?:item|material)\s*code(?:\s*物料编码)?|物料编码|"
        r"rev(?:ision)?\.?\s*(?:版本|版次)?|"
        r"status|signature|date|设备名称|设备描述|文件编号|文档名称|N/?A)", text, re.I))


UNIT_RE = re.compile(
    r'℃|℉|°\s*[CF]|\bdeg(?:ree)?s?\s*[CF]\b|'
    r'(?<![a-z])(?:bar(?:\s*\(\s*g\s*\)|\s*-?\s*g)?|[mk]?pa(?:\s*\(\s*g\s*\)|\s*g)?|psi(?:g)?)(?![a-z])',
    re.I,
)

PRESSURE_UNIT_RE = re.compile(
    r"(?<![a-z])(?:bar(?:\s*\(\s*g\s*\)|\s*-?\s*g)?|"
    r"[mk]?pa(?:\s*\(\s*g\s*\)|\s*g)?|psi(?:g)?)(?![a-z])",
    re.I,
)
PRESSURE_NUMBER_RE = re.compile(r"(?<![a-zA-Z])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?![a-zA-Z])")
PRESSURE_OUTPUT_UNIT = "MPa G"
TEMPERATURE_UNIT_RE = re.compile(
    r"(?:℃|℉|°\s*[CF]|\bdeg(?:ree)?s?\s*[CF]\b)",
    re.I,
)


def extract_unit(value):
    matches = [m.group().strip() for m in UNIT_RE.finditer(str(value or ''))]
    return ' / '.join(dict.fromkeys(matches)) or None


def is_unit_text(value):
    text = str(value or '').strip()
    return bool(extract_unit(text)) and not UNIT_RE.sub('', text).strip(' ()[]/（）：:')


def unit_kind(value):
    text = str(value or "")
    temperature = bool(re.search(r"℃|℉|°\s*[CF]|\bdeg(?:ree)?s?\s*[CF]\b", text, re.I))
    pressure = bool(re.search(r"(?<![a-z])(?:bar(?:\s*-?\s*g)?|[mk]?pa|psi(?:g)?)(?![a-z])", text, re.I))
    return 'mixed' if temperature and pressure else 'temperature' if temperature else 'pressure' if pressure else None


def _pressure_unit_info(value):
    """Return ``(factor_to_mpa, canonical_unit)`` for a pressure unit."""
    match = PRESSURE_UNIT_RE.search(str(value or ""))
    if not match:
        return None
    unit = re.sub(r"\s+", "", match.group()).casefold()
    if unit.startswith("bar"):
        return Decimal("0.1"), PRESSURE_OUTPUT_UNIT
    if unit.startswith("psi"):
        return Decimal("0.006894757293168"), PRESSURE_OUTPUT_UNIT
    if unit.startswith("kpa"):
        return Decimal("0.001"), PRESSURE_OUTPUT_UNIT
    if unit.startswith("pa"):
        return Decimal("0.000001"), PRESSURE_OUTPUT_UNIT
    return Decimal("1"), PRESSURE_OUTPUT_UNIT


def normalize_pressure_unit(value):
    """Normalize a standalone pressure unit to the Equipment List unit."""
    return PRESSURE_OUTPUT_UNIT if _pressure_unit_info(value) else value


def normalize_pressure_text(value):
    """Replace pressure-unit labels in provenance text without changing numbers."""
    if not isinstance(value, str):
        return value
    return PRESSURE_UNIT_RE.sub(PRESSURE_OUTPUT_UNIT, value)


def _format_decimal(value: Decimal) -> str:
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def normalize_pressure_value(value, unit=None):
    """Convert pressure values to unitless MPa values.

    Recognized pressure units are converted to MPa first.  The public JSON and
    Equipment List store the numeric/text value without a unit suffix; the
    field/header carries the unit semantics.
    """
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return value
    if is_missing_measurement(value):
        return value

    value_text = str(value).strip()
    value_info = _pressure_unit_info(value_text)
    unit_info = _pressure_unit_info(unit)
    info = value_info or unit_info
    if info is None:
        return value
    # A misplaced pressure value in a temperature field is corrected by the
    # design-field validator first; do not turn a temperature into pressure.
    if value_info is None and unit_kind(value_text) == "temperature":
        return value

    factor, output_unit = info
    if isinstance(value, (int, float)) and value_info is None and factor == Decimal("1"):
        return value

    base_text = value_text
    if value_info:
        base_text = PRESSURE_UNIT_RE.sub("", base_text, count=1).strip()
    if not base_text:
        return ""

    def replace_number(match):
        try:
            return _format_decimal(Decimal(match.group()) * factor)
        except InvalidOperation:
            return match.group()

    converted = PRESSURE_NUMBER_RE.sub(replace_number, base_text)
    return converted


def normalize_temperature_value(value, unit=None):
    """Remove temperature-unit suffixes while preserving the source value."""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return value
    if is_missing_measurement(value):
        return value
    text = str(value).strip()
    if TEMPERATURE_UNIT_RE.search(text):
        return TEMPERATURE_UNIT_RE.sub("", text).strip()
    if TEMPERATURE_UNIT_RE.search(str(unit or "")):
        return value if isinstance(value, (int, float)) else text
    return value


def normalize_measurement_value(value, unit=None):
    """Normalize a pressure or temperature value without a unit suffix."""
    if _pressure_unit_info(value) or _pressure_unit_info(unit):
        return normalize_pressure_value(value, unit)
    if TEMPERATURE_UNIT_RE.search(str(value or "")) or TEMPERATURE_UNIT_RE.search(str(unit or "")):
        return normalize_temperature_value(value, unit)
    return value


def normalize_pressure_fields(fields):
    """Normalize values whose field label identifies them as pressures."""
    if not isinstance(fields, dict):
        return fields
    for key, value in list(fields.items()):
        text = str(key)
        is_pressure_label = (
            re.search(r"press|pressure|压力|背压", text, re.I)
            or re.search(r"OP\.?\s*CONDITION|操作条件", text, re.I)
            or re.search(r"DES\.?\s*CONDITION|设计条件", text, re.I)
        )
        if is_pressure_label and not re.search(
            r"temp|temperature|温度", text, re.I
        ):
            if re.search(r"\bunit\b|单位", text, re.I):
                fields[key] = ""
            else:
                fields[key] = normalize_pressure_value(value)
    return fields


def normalize_temperature_fields(fields):
    """Remove units from values whose field label identifies temperatures."""
    if not isinstance(fields, dict):
        return fields
    for key, value in list(fields.items()):
        text = str(key)
        if re.search(r"temp|temperature|温度", text, re.I) and not re.search(
            r"press|pressure|压力", text, re.I
        ):
            if re.search(r"\bunit\b|单位", text, re.I):
                fields[key] = ""
            else:
                fields[key] = normalize_temperature_value(value)
    return fields


def normalize_pressure_audit(audit):
    """Normalize pressure values inside field provenance/validation records."""
    if isinstance(audit, list):
        for item in audit:
            normalize_pressure_audit(item)
        return audit
    if not isinstance(audit, dict):
        return audit
    original_unit = audit.get("unit")
    for key, value in list(audit.items()):
        if key == "unit":
            audit[key] = normalize_pressure_unit(value)
        elif key in {"header", "text"}:
            audit[key] = normalize_pressure_text(value)
        elif key == "raw_value":
            audit[key] = normalize_measurement_value(value, original_unit)
        elif key in {"original", "result"} and isinstance(value, dict):
            for field, field_value in list(value.items()):
                value[field] = normalize_measurement_value(field_value)
        elif isinstance(value, dict):
            normalize_pressure_audit(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    normalize_pressure_audit(item)
    return audit


def validate_design_fields(fields, scope, evidence=None):
    """Correct only a fully inverted pair; quarantine one-sided unit conflicts."""
    pressure, temperature = fields.get('设计压力'), fields.get('设计温度')
    evidence = evidence or {}

    def kind(field, value):
        if is_missing_measurement(value):
            return None
        return unit_kind(value) or unit_kind(evidence.get(field, {}).get('unit'))

    def with_unit(field, value):
        unit = evidence.get(field, {}).get('unit')
        return join_value_unit(value, unit) if not unit_kind(value) and unit else value

    pk, tk = kind('设计压力', pressure), kind('设计温度', temperature)
    if pk != 'temperature' and tk != 'pressure' and 'mixed' not in (pk, tk):
        return []
    original = {'设计压力': pressure, '设计温度': temperature}
    swapped = pk == 'temperature' and tk == 'pressure'
    replacements = {'设计压力': with_unit('设计温度', temperature), '设计温度': with_unit('设计压力', pressure)} if swapped else {
        '设计压力': None if pk in ('temperature', 'mixed') else pressure,
        '设计温度': None if tk in ('pressure', 'mixed') else temperature,
    }
    # All semantic aliases must agree; keep the original values in the audit record.
    for key in list(fields):
        if re.search(r'\bunit\b|单位', key, re.I):
            continue
        if key == '设计压力' or re.search(r'(?:DES\.|DESIGN|设计).*(?:PRESS|压力)', key, re.I) or key == 'DES. CONDITION 设计条件':
            fields[key] = replacements['设计压力']
        elif key == '设计温度' or re.search(r'(?:DES\.|DESIGN|设计).*(?:TEMP|温度)', key, re.I):
            fields[key] = replacements['设计温度']
    fields.update(replacements)
    return [{'scope': scope, 'code': 'design_units_swapped' if swapped else 'design_unit_conflict',
             'status': 'corrected' if swapped else 'needs_review', 'original': original,
             'evidence': evidence,
             'result': replacements.copy(),
             'reason': '压力与温度单位成对颠倒，按显式单位交换' if swapped else '单位与字段不符，异常字段留空，需人工确认'}]
