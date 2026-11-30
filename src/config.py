"""Application settings, resolved relative to the project root."""
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings

ROOT = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    storage_backend: str = "local"
    project_storage_root: str = "project_data"
    project_authoritative_dirs: dict[str, list[str]] = Field(default_factory=dict)
    minio_endpoint: str = ""
    minio_access_key: str = ""
    minio_secret_key: str = ""
    minio_bucket: str = "pid-projects"
    minio_secure: bool = False
    model_fallback_enabled: bool = False
    model_fallback_url: str = "http://127.0.0.1:18088"
    model_fallback_model: str = "qwen3-4b-instruct-2507-q4km-a06e946"
    model_fallback_timeout: float = Field(default=30, gt=0, le=120)
    model_fallback_file_timeout: float = Field(default=120, gt=0, le=600)
    model_fallback_max_requests: int = Field(default=24, ge=1, le=100)
    model_config = {
        "env_file": str(ROOT / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }
