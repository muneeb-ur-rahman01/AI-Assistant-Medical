"""Runtime configuration loaded from environment variables (and an optional .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Settings:
    env: str
    database_url: str
    redis_url: str | None
    encryption_key: str | None
    data_dir: Path
    knowledge_dir: Path
    bootstrap_admin_email: str | None
    bootstrap_admin_password: str | None
    region: str
    retention_days: int
    llm_base_url: str | None
    llm_model: str | None
    llm_api_key: str | None
    asr_model: str
    asr_device: str
    rag_backend: str
    qdrant_url: str
    rag_min_score: float
    audio_store: str
    s3_bucket: str | None
    s3_endpoint_url: str | None
    max_followups: int = 10
    max_asks_per_field: int = 2

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(BASE_DIR / ".env")
    data_dir = Path(os.environ.get("MEDIVOICE_DATA_DIR", BASE_DIR / "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.get("MEDIVOICE_ENV", "development")
    settings = Settings(
        env=env,
        database_url=os.environ.get("DATABASE_URL") or f"sqlite:///{(data_dir / 'medivoice.db').as_posix()}",
        redis_url=os.environ.get("REDIS_URL") or None,
        encryption_key=os.environ.get("MEDIVOICE_ENCRYPTION_KEY") or None,
        data_dir=data_dir,
        knowledge_dir=Path(os.environ.get("MEDIVOICE_KNOWLEDGE_DIR", BASE_DIR / "data" / "knowledge")),
        bootstrap_admin_email=os.environ.get("MEDIVOICE_BOOTSTRAP_ADMIN_EMAIL") or None,
        bootstrap_admin_password=os.environ.get("MEDIVOICE_BOOTSTRAP_ADMIN_PASSWORD") or None,
        region=os.environ.get("MEDIVOICE_REGION", "PK"),
        retention_days=int(os.environ.get("MEDIVOICE_RETENTION_DAYS", "30")),
        llm_base_url=os.environ.get("LLM_BASE_URL") or None,
        llm_model=os.environ.get("LLM_MODEL") or None,
        llm_api_key=os.environ.get("LLM_API_KEY") or None,
        asr_model=os.environ.get("ASR_MODEL", "small"),
        asr_device=os.environ.get("ASR_DEVICE", "cpu"),
        rag_backend=os.environ.get("RAG_BACKEND", "bm25"),
        qdrant_url=os.environ.get("QDRANT_URL", "http://localhost:6333"),
        rag_min_score=float(os.environ.get("RAG_MIN_SCORE", "1.5")),
        audio_store=os.environ.get("AUDIO_STORE", "local"),
        s3_bucket=os.environ.get("S3_BUCKET") or None,
        s3_endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
    )
    if settings.is_production:
        if not settings.encryption_key:
            raise RuntimeError("MEDIVOICE_ENCRYPTION_KEY is required in production")
    return settings


@lru_cache
def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8-sig") as fh:
        return yaml.safe_load(fh)


def region_config(region: str | None = None) -> dict:
    regions = load_yaml("regions.yaml")["regions"]
    code = region or get_settings().region
    return regions.get(code) or regions["DEFAULT"]
