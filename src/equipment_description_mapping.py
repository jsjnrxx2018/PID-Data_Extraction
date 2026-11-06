import re
from functools import lru_cache
from pathlib import Path

MAPPING_PATH = Path(__file__).resolve().parent.parent / 'rules' / ('\u8bbe\u5907\u540d\u79f0-\u8bbe\u5907\u63cf\u8ff0\u6620\u5c04\u8868.xlsx')


def _normalize(value):
    # Preserve punctuation, word order and device qualifiers.
    return re.sub(r'\s+', ' ', str(value)).strip().casefold()


def _aliases(value):
    text = str(value).strip()
    parts = [text, *text.splitlines()]
    # Some rows concatenate English and Chinese without a newline.
    for line in text.splitlines():
        match = re.fullmatch(r'([^\u3400-\u9fff]+)([\u3400-\u9fff].*)', line.strip())
        if match and len(match.group(1).strip()) > 1:
            parts.extend(match.groups())
    return tuple(dict.fromkeys(part.strip() for part in parts if part.strip()))


@lru_cache(maxsize=4)
def _load_mapping(path, modified, size):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    result = []
    try:
        for sheet in wb:
            for row in sheet.iter_rows(min_row=2, values_only=True):
                if len(row) >= 2 and row[0] and row[1]:
                    result.append((str(row[0]).strip(), str(row[1]).strip(), _aliases(row[0])))
    finally:
        wb.close()
    return tuple(result)




NAME_PAIRS_PATH = MAPPING_PATH.parent / ('\u8bbe\u5907\u540d\u79f0-\u4e2d\u82f1\u6587\u5bf9\u7167.xlsx')
TARGETS_PATH = MAPPING_PATH.parent / 'equipment-description-targets.json'


@lru_cache(maxsize=4)
def _load_name_pairs(path, modified, size):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    pairs = []
    try:
        for sheet in wb:
            for row in sheet.iter_rows(min_row=2, values_only=True):
                if len(row) >= 2 and row[0] and row[1]:
                    pairs.append({_normalize(alias) for value in row[:2] for alias in _aliases(value)})
    finally:
        wb.close()
    return pairs


@lru_cache(maxsize=4)
def _load_targets(path, modified, size):
    import json
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _unique_result(matches, method, **extra):
    if not matches or len({description for _, description in matches}) != 1:
        return None
    label, description = matches[0]
    return {'name': label, 'description': description, 'score': 1.0,
            'method': method, 'review_required': False, **extra}


def _match_equipment_description_exact(name, state=None):
    if name is None or not str(name).strip() or not MAPPING_PATH.exists():
        return None
    stat = MAPPING_PATH.stat()
    entries = _load_mapping(str(MAPPING_PATH), stat.st_mtime_ns, stat.st_size)
    queries = {_normalize(alias) for alias in _aliases(name)}
    def find(keys):
        return [(label, description) for label, description, aliases in entries
                if keys.intersection(_normalize(alias) for alias in aliases)]
    direct = find(queries)
    if direct:
        if state is not None:
            state['had_candidates'] = True
        return _unique_result(direct, 'exact')
    expanded = set(queries)
    if NAME_PAIRS_PATH.exists():
        stat = NAME_PAIRS_PATH.stat()
        pairs = _load_name_pairs(str(NAME_PAIRS_PATH), stat.st_mtime_ns, stat.st_size)
        while True:
            previous = set(expanded)
            for pair in pairs:
                if pair & expanded:
                    expanded.update(pair)
            if expanded == previous:
                break
    translated = find(expanded)
    if translated:
        if state is not None:
            state['had_candidates'] = True
        return _unique_result(translated, 'bilingual_exact', dictionary=NAME_PAIRS_PATH.name)
    if not TARGETS_PATH.exists():
        return None
    stat = TARGETS_PATH.stat()
    rules = _load_targets(str(TARGETS_PATH), stat.st_mtime_ns, stat.st_size)
    applicable = [rule for rule in rules if _normalize(rule['source_name']) in expanded]
    results = []
    for rule in applicable:
        matches = find({_normalize(rule['target_name'])})
        if matches and state is not None:
            state['had_candidates'] = True
        result = _unique_result(matches, rule['method'], review_required=True,
                               rule_source=rule['source_name'], target=rule['target_name'])
        if result:
            results.append(result)
    if not results or len({r['description'] for r in results}) != 1:
        return None
    return results[0]


def match_equipment_description(name):
    """Keep full-name matching first; strip only a leading operation as fallback."""
    state = {}
    matched = _match_equipment_description_exact(name, state)
    if matched or state.get('had_candidates'):
        return matched
    if name is None or not str(name).strip():
        return None
    results = []
    for alias in _aliases(name):
        base = re.sub(
            r'^(?:(?:manual|pneumatic)(?=\s|_|-|[\u3400-\u9fff])[\s_-]*|(?:手动|气动)\s*)',
            '', alias.strip(), count=1, flags=re.I,
        ).strip()
        if not base or base == alias.strip():
            continue
        base_state = {}
        result = _match_equipment_description_exact(base, base_state)
        if base_state.get('had_candidates') and result is None:
            return None
        if result:
            results.append({**result, 'method': 'operation_prefix_fallback',
                            'base_method': result['method'], 'base_name': base})
    if not results or len({result['description'] for result in results}) != 1:
        return None
    return results[0]
