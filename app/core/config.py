"""Web 服务配置（pydantic-settings）。"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PDC 智能中枢"
    secret_key: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    admin_username: str = "admin"
    admin_password: str = "admin123"
    db_url: str = f"sqlite:///{BASE_DIR / 'pdc_web.db'}"
    rate_limit_chat: str = "30/minute"
    rate_limit_login: str = "5/minute"
    dlp_rules_path: str = str(BASE_DIR / "config" / "dlp_rules.json")

    # RAG
    ollama_model: str = "qwen2.5:7b"
    ollama_base_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    collection_name: str = "three_body"
    vector_store_dir: str = str(BASE_DIR / "vector_store")
    data_dir: str = str(BASE_DIR / "data")
    retrieval_top_k: int = 5
    retrieval_alpha: float = 0.5  # 1=纯向量 0=纯BM25
    chunk_size: int = 500
    chunk_overlap: int = 80
    tavily_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
