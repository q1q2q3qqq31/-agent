import os
from dataclasses import dataclass
from pathlib import Path

# Disable Chroma/telemetry noise in local developer environments.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2:latest")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    book_path: str = os.getenv("BOOK_PATH", str(BASE_DIR / "data"))
    collection_name: str = os.getenv("COLLECTION_NAME", "three_body")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "80"))


settings = Settings()
