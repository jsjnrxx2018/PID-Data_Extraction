"""Brand library loading and supplier name standardization."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BRAND_JSON = ROOT / "rules" / "公司品牌.json"
DEFAULT_BRAND_ALIASES = ROOT / "rules" / "品牌.txt"


@dataclass(frozen=True)
class BrandMatch:
    original: str
    standard_name: str
    matched_alias: str
    match_type: str


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _norm(value: Any) -> str:
    text = _clean_text(value).casefold()
    text = text.replace("‐", "-").replace("‑", "-").replace("–", "-").replace("—", "-")
    return re.sub(r"[\s\\/_.,;:()（）\\[\\]{}'\"`+-]+", "", text)


def _standard_name(entry: dict[str, Any]) -> str:
    for key in ("简称", "英文名", "中文名"):
        value = _clean_text(entry.get(key))
        if value:
            return value
    return ""


def _aliases_for_entry(entry: dict[str, Any]) -> set[str]:
    aliases = {_clean_text(entry.get(key)) for key in ("中文名", "英文名", "简称")}
    aliases.add(_standard_name(entry))
    return {alias for alias in aliases if alias}


def _load_json_entries(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"品牌库必须是数组：{path}")
    return [entry for entry in data if isinstance(entry, dict)]


@lru_cache(maxsize=8)
def _company_brand_aliases(path: Path, modified_ns: int, size: int) -> dict[str, str]:
    candidates: dict[str, set[str]] = {}
    for entry in _load_json_entries(path):
        standard = _standard_name(entry)
        if not standard:
            continue
        for alias in _aliases_for_entry(entry):
            key = _norm(alias)
            if key:
                candidates.setdefault(key, set()).add(standard)
    return {key: next(iter(names)) for key, names in candidates.items() if len(names) == 1}


def match_company_brand_exact(value: Any, path: Path = DEFAULT_BRAND_JSON) -> str | None:
    """Return a unique company JSON alias match without consulting other dictionaries."""
    key = _norm(value)
    if not key:
        return None
    try:
        stat = path.stat()
        return _company_brand_aliases(path, stat.st_mtime_ns, stat.st_size).get(key)
    except (OSError, ValueError):
        return None


def _load_alias_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@lru_cache(maxsize=8)
def load_brand_index(
    brand_json: str | Path = DEFAULT_BRAND_JSON,
    alias_txt: str | Path = DEFAULT_BRAND_ALIASES,
) -> dict[str, Any]:
    """Load brand records and return a normalized alias index."""
    entries = _load_json_entries(Path(brand_json))
    alias_to_standard: dict[str, str] = {}
    alias_display: dict[str, str] = {}
    standard_aliases: dict[str, set[str]] = {}

    for entry in entries:
        standard = _standard_name(entry)
        if not standard:
            continue
        standard_aliases.setdefault(standard, set())
        for alias in _aliases_for_entry(entry):
            key = _norm(alias)
            if not key:
                continue
            alias_to_standard[key] = standard
            alias_display[key] = alias
            standard_aliases[standard].add(alias)

    for alias in _load_alias_lines(Path(alias_txt)):
        key = _norm(alias)
        if not key or key in alias_to_standard:
            continue
        best_standard = _closest_standard(key, alias_to_standard)
        alias_to_standard[key] = best_standard or alias
        alias_display[key] = alias
        standard_aliases.setdefault(alias_to_standard[key], set()).add(alias)

    searchable_aliases = sorted(alias_to_standard, key=len, reverse=True)
    return {
        "alias_to_standard": alias_to_standard,
        "alias_display": alias_display,
        "searchable_aliases": searchable_aliases,
        "standard_aliases": {key: sorted(value) for key, value in standard_aliases.items()},
    }


def _closest_standard(alias_key: str, alias_to_standard: dict[str, str]) -> str | None:
    from difflib import SequenceMatcher

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", alias_key))
    if len(alias_key) < (2 if has_cjk else 5):
        return None
    best_key = ""
    best_score = 0.0
    for known_key in alias_to_standard:
        if len(known_key) < (2 if has_cjk else 5):
            continue
        score = SequenceMatcher(None, alias_key, known_key).ratio()
        if score > best_score:
            best_key = known_key
            best_score = score
    threshold = 0.75 if has_cjk else 0.88
    return alias_to_standard[best_key] if best_score >= threshold else None


def match_brand(value: Any) -> BrandMatch | None:
    original = _clean_text(value)
    if not original:
        return None
    index = load_brand_index()
    alias_to_standard = index["alias_to_standard"]
    alias_display = index["alias_display"]
    normalized = _norm(original)
    if normalized in alias_to_standard:
        return BrandMatch(original, alias_to_standard[normalized], alias_display[normalized], "exact")

    for alias_key in index["searchable_aliases"]:
        if len(alias_key) <= 3:
            continue
        if alias_key in normalized:
            return BrandMatch(original, alias_to_standard[alias_key], alias_display[alias_key], "contains")

    closest = _closest_standard(normalized, alias_to_standard)
    if closest:
        return BrandMatch(original, closest, original, "fuzzy")
    return None


def standardize_brand_name(value: Any) -> Any:
    match = match_brand(value)
    return match.standard_name if match else value


def _is_supplier_field(key: Any) -> bool:
    text = str(key).casefold()
    return bool(
        "供应商" in text
        or "厂家" in text
        or "品牌" in text
        or re.search(r"\b(supplier|vendor|manufacturer|sup'?r|brand)\b", text)
    )


def standardize_brand_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize supplier-like fields in parser output in place and return data."""
    if "供应商" in data:
        data["供应商"] = standardize_brand_name(data.get("供应商"))

    for detail in data.get("关联明细") or []:
        fields = detail.get("字段") if isinstance(detail, dict) else None
        if not isinstance(fields, dict):
            continue
        for key, value in list(fields.items()):
            if _is_supplier_field(key):
                fields[key] = standardize_brand_name(value)
    return data
