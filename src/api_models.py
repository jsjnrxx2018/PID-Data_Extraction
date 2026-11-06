"""Response contracts shared by the export endpoints."""
from typing import Any

from pydantic import BaseModel


class EquipmentListExportResp(BaseModel):
    file_id: str
    filename: str
    download_url: str
    json_filename: str | None = None
    json_download_url: str | None = None
    uploaded_files: int = 0
    source_files: int = 0
    written_rows: int = 0
    report: dict[str, Any] = {}


class BatchJsonExportResp(BaseModel):
    file_id: str
    filename: str
    download_url: str
    report: dict[str, Any] = {}


class EquipmentJsonExportResp(BaseModel):
    file_id: str
    filename: str
    download_url: str
    uploaded_files: int = 0
    success_files: int = 0
    failed_files: int = 0
    report: dict[str, Any] = {}


class SingleJsonExportResp(BaseModel):
    file_id: str
    filename: str
    download_url: str
    source_filename: str
    summary: dict[str, Any] = {}


class ProjectJsonExportResp(BaseModel):
    project_id: str
    file_id: str
    filename: str
    download_url: str
    latest_url: str
    equipment_list_filename: str | None = None
    equipment_list_download_url: str | None = None
    equipment_list_latest_url: str | None = None
    source_prefix: str = ""
    source_files: int = 0
    uploaded_files: int = 0
    success_files: int = 0
    failed_files: int = 0
    missing_pid_files: int = 0
    equipment_count: int = 0
    storage_backend: str = "local"
    storage_prefix: str = ""
    report: dict[str, Any] = {}
