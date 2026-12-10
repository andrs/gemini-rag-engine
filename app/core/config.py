from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_path: str | None = None
    qdrant_collection: str = "documents"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash"
    gemini_timeout_seconds: float = Field(default=120.0, gt=0)
    gemini_max_attempts: int = Field(default=3, ge=1)
    embedding_model: str = "gemini-embedding-2"
    embedding_vector_size: int = Field(default=768, ge=128, le=3072)
    upload_dir: Path = Path("app/storage/uploaded_docs")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
