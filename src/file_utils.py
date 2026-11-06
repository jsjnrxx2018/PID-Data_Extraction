"""Filename validation, source selection and safe ZIP extraction."""
import re
import shutil
import zipfile
from pathlib import Path


def indexed_upload_destination(upload_root: Path, index: int, filename: str) -> Path:
    """Build an indexed upload path, rejecting names outside its batch folder."""
    upload_root = upload_root.resolve()
    destination = (upload_root / f"{index:03d}_{filename}").resolve()
    if destination.parent != upload_root:
        raise ValueError("文件路径不在上传目录内")
    return destination


def _safe_upload_name(filename: str) -> str:
    name = Path(filename).name
    has_control_character = any(ord(character) < 32 or ord(character) == 127 for character in filename)
    if (
        not name
        or name in {".", ".."}
        or name != filename
        or "\\" in filename
        or '"' in filename
        or has_control_character
    ):
        raise ValueError("文件名包含不安全路径")
    return name


def _safe_project_id(project_id: str) -> str:
    value = project_id.strip()
    has_control_character = any(ord(character) < 32 or ord(character) == 127 for character in value)
    if (
        not value
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or '"' in value
        or has_control_character
        or ".." in Path(value).parts
        or len(value) > 80
    ):
        raise ValueError("project_id 包含不安全路径")
    return value


def _is_equipment_file_id(file_id: str) -> bool:
    # Keep accepting legacy IDs so previously generated downloads remain usable.
    return bool(
        re.fullmatch(r"[0-9a-f]{12}", file_id)
        or re.fullmatch(r"[0-9]{8}_[0-9]{6}_[0-9a-f]{8}", file_id)
    )


def _safe_project_subpath(value: str | None) -> str:
    if value is None:
        return ""
    raw = value.strip().replace("\\", "/").strip("/")
    if not raw:
        return ""
    parts = [part for part in raw.split("/") if part]
    if any(part in {".", ".."} for part in parts):
        raise ValueError("source_prefix 包含不安全路径")
    return "/".join(parts)


def _project_excel_suffixes() -> set[str]:
    return {".xls", ".xlsx", ".xlsm"}


def _is_project_source_excel(relative_path: str, allow_generated_dirs: bool = False) -> bool:
    suffix = Path(relative_path).suffix.lower()
    if suffix not in _project_excel_suffixes():
        return False
    parts = Path(relative_path).parts
    ignored_dirs = {"cleaned", "json", "outputs", "list"}
    if not allow_generated_dirs and any(part.casefold() in ignored_dirs for part in parts[:-1]):
        return False
    return True


def _decoded_zip_member_name(name: str) -> str:
    # Recover legacy Chinese ZIP names stored as GBK/UTF-8 bytes without the UTF-8 flag.
    try:
        raw_name = name.encode("cp437")
    except UnicodeEncodeError:
        return name

    def score(value: str) -> tuple[int, int]:
        han = sum("\u3400" <= char <= "\u9fff" for char in value)
        mojibake = sum(char in "\u00c3\u00c2\u00e2\u00f0\u00fd\u00fe" for char in value)
        return han, -mojibake

    best = name
    for encoding in ("utf-8", "gbk"):
        try:
            candidate = raw_name.decode(encoding)
        except UnicodeDecodeError:
            continue
        if score(candidate) > score(best):
            best = candidate
    return best


def _safe_extract_zip(zip_path: Path, destination: Path) -> None:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            for member in archive.infolist():
                member_name = _decoded_zip_member_name(member.filename).replace("\\", "/")
                member_path = Path(member_name)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise ValueError(f"Unsafe ZIP path: {member.filename}")
                target = (destination / member_path).resolve()
                if destination != target and destination not in target.parents:
                    raise ValueError(f"Unsafe ZIP path: {member.filename}")
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
    except zipfile.BadZipFile as error:
        raise ValueError("Cannot read ZIP file") from error


def _relative_json_path(excel_path: Path, source_root: Path) -> Path:
    relative = excel_path.relative_to(source_root)
    return relative.with_name(f"{relative.stem}_extracted.json")
