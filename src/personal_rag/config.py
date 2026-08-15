"""Application settings and local first-run configuration."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Mapping

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"

LOCAL_SETTING_KEYS = {
    "llm_base_url",
    "llm_api_key",
    "llm_model",
    "ocr_base_url",
    "ocr_api_key",
    "ocr_model",
    "embedding_provider",
    "embedding_model",
    "embedding_dimension",
    "top_k",
    "score_threshold",
    "max_file_size_mb",
}


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _resolve_data_dir(value: str | Path | None) -> Path:
    path = Path(value or os.getenv("PERSONAL_RAG_DATA_DIR", DEFAULT_DATA_DIR))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    uploads_dir: Path
    runtime_dir: Path
    database_path: Path
    local_settings_path: Path
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 60.0
    ocr_base_url: str = ""
    ocr_api_key: str = ""
    ocr_model: str = ""
    ocr_timeout_seconds: float = 120.0
    embedding_provider: str = "hash"
    embedding_model: str = "hashing-char-v1"
    embedding_dimension: int = 768
    top_k: int = 5
    score_threshold: float = 0.08
    max_file_size_mb: int = 25
    max_question_length: int = 2000
    chunk_size: int = 900
    chunk_overlap: int = 120

    @property
    def llm_ready(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)

    @property
    def ocr_ready(self) -> bool:
        return bool(self.ocr_base_url and self.ocr_model)

    @property
    def ocr_version(self) -> str:
        if not self.ocr_ready:
            return "disabled"
        return f"openai-compatible:{self.ocr_base_url}:{self.ocr_model}"

    @property
    def embedding_version(self) -> str:
        return f"{self.embedding_provider}:{self.embedding_model}:{self.embedding_dimension}"

    def ensure_directories(self) -> None:
        for path in (self.data_dir, self.uploads_dir, self.runtime_dir):
            path.mkdir(parents=True, exist_ok=True)

    def public_dict(self) -> dict[str, Any]:
        return {
            "llm_base_url": self.llm_base_url,
            "llm_model": self.llm_model,
            "has_api_key": bool(self.llm_api_key),
            "masked_api_key": mask_secret(self.llm_api_key),
            "llm_ready": self.llm_ready,
            "ocr_base_url": self.ocr_base_url,
            "ocr_model": self.ocr_model,
            "has_ocr_api_key": bool(self.ocr_api_key),
            "masked_ocr_api_key": mask_secret(self.ocr_api_key),
            "ocr_ready": self.ocr_ready,
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model,
            "embedding_dimension": self.embedding_dimension,
            "top_k": self.top_k,
            "score_threshold": self.score_threshold,
            "max_file_size_mb": self.max_file_size_mb,
            "data_dir": str(self.data_dir),
        }


def load_settings(*, data_dir: str | Path | None = None) -> Settings:
    """Load defaults, local JSON settings, then environment overrides."""
    load_dotenv(ENV_PATH, override=False)
    resolved_data_dir = _resolve_data_dir(data_dir)
    runtime_dir = resolved_data_dir / "runtime"
    local_settings_path = runtime_dir / "settings.json"
    local = _read_json(local_settings_path)

    def value(env_name: str, local_name: str, default: Any) -> Any:
        environment = os.getenv(env_name)
        return environment if environment is not None else local.get(local_name, default)

    provider = str(value("EMBEDDING_PROVIDER", "embedding_provider", "hash")).strip().lower()
    if provider not in {"hash", "openai"}:
        provider = "hash"

    settings = Settings(
        project_root=PROJECT_ROOT,
        data_dir=resolved_data_dir,
        uploads_dir=resolved_data_dir / "uploads",
        runtime_dir=runtime_dir,
        database_path=runtime_dir / "personal_rag.db",
        local_settings_path=local_settings_path,
        llm_base_url=str(value("LLM_BASE_URL", "llm_base_url", "")).strip(),
        llm_api_key=str(value("LLM_API_KEY", "llm_api_key", "")).strip(),
        llm_model=str(value("LLM_MODEL", "llm_model", "")).strip(),
        llm_timeout_seconds=_as_float(os.getenv("LLM_TIMEOUT_SECONDS"), 60.0),
        ocr_base_url=str(value("OCR_BASE_URL", "ocr_base_url", "")).strip(),
        ocr_api_key=str(value("OCR_API_KEY", "ocr_api_key", "")).strip(),
        ocr_model=str(value("OCR_MODEL", "ocr_model", "")).strip(),
        ocr_timeout_seconds=_as_float(os.getenv("OCR_TIMEOUT_SECONDS"), 120.0),
        embedding_provider=provider,
        embedding_model=str(value("EMBEDDING_MODEL", "embedding_model", "hashing-char-v1")).strip() or "hashing-char-v1",
        embedding_dimension=max(64, _as_int(value("EMBEDDING_DIMENSION", "embedding_dimension", 768), 768)),
        top_k=max(1, min(20, _as_int(value("RETRIEVAL_TOP_K", "top_k", 5), 5))),
        score_threshold=max(-1.0, min(1.0, _as_float(value("RETRIEVAL_SCORE_THRESHOLD", "score_threshold", 0.08), 0.08))),
        max_file_size_mb=max(1, min(200, _as_int(value("MAX_FILE_SIZE_MB", "max_file_size_mb", 25), 25))),
        max_question_length=max(100, _as_int(os.getenv("MAX_QUESTION_LENGTH"), 2000)),
        chunk_size=max(200, _as_int(os.getenv("CHUNK_SIZE"), 900)),
        chunk_overlap=max(0, _as_int(os.getenv("CHUNK_OVERLAP"), 120)),
    )
    if settings.chunk_overlap >= settings.chunk_size:
        settings = Settings(**{**settings.__dict__, "chunk_overlap": settings.chunk_size // 6})
    settings.ensure_directories()
    return settings


def save_local_settings(path: Path, updates: Mapping[str, Any]) -> dict[str, Any]:
    """Persist UI settings atomically without ever returning the secret value."""
    path.parent.mkdir(parents=True, exist_ok=True)
    current = _read_json(path)
    for key, raw_value in updates.items():
        if key not in LOCAL_SETTING_KEYS or raw_value is None:
            continue
        if key in {"llm_api_key", "ocr_api_key"} and str(raw_value).strip() in {"", "********"}:
            continue
        current[key] = raw_value
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return {key: value for key, value in current.items() if key not in {"llm_api_key", "ocr_api_key"}}


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "******"
    return f"{value[:3]}{'*' * min(12, len(value) - 5)}{value[-2:]}"
