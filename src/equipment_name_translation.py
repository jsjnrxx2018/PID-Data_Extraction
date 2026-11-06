"""Append dictionary Chinese names at export time, preserving parser inputs."""
import re
from functools import lru_cache
from pathlib import Path

NAME_PAIRS_PATH = Path(__file__).resolve().parent.parent / 'rules' / '设备名称-中英文对照.xlsx'

def _key(value):
    return re.sub(r'\s+', ' ', str(value)).strip().casefold()

@lru_cache(maxsize=4)
def _load(path, modified, size):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    entries = {}
    try:
        for sheet in wb:
            rows = sheet.iter_rows(values_only=True)
            header = next(rows, ())
            labels = [_key(v) for v in header]
            if '英文' not in labels or '中文' not in labels:
                continue
            en_col, cn_col = labels.index('英文'), labels.index('中文')
            for row in rows:
                if len(row) <= max(en_col, cn_col) or not row[en_col] or not row[cn_col]:
                    continue
                cn = str(row[cn_col]).strip()
                for alias in str(row[en_col]).splitlines():
                    if alias.strip():
                        entries.setdefault(_key(alias), set()).add(cn)
    finally:
        wb.close()
    return entries

def bilingual_equipment_name(value):
    # Chinese and existing bilingual names stay unchanged, including Block阀.
    if not isinstance(value, str) or re.search(r'[\u3400-\u9fff]', value) or not re.search(r'[a-z]', value, re.I):
        return value
    if not NAME_PAIRS_PATH.is_file():
        return value
    stat = NAME_PAIRS_PATH.stat()
    matches = _load(str(NAME_PAIRS_PATH), stat.st_mtime_ns, stat.st_size).get(_key(value), set())
    # Never choose arbitrarily between contradictory dictionary entries.
    if len(matches) != 1:
        return value
    cn = next(iter(matches))
    if not re.search(r'[\u3400-\u9fff]', cn):
        return value
    return value + '\n' + cn
