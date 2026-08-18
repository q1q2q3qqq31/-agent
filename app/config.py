"""Application configuration & runtime paths.

Development mode (not frozen): APP_DATA_DIR == project root, so all existing
paths behave exactly as before.

Packaged mode (PyInstaller frozen): read-only bundled resources live under
BUNDLE_DIR (sys._MEIPASS); all writable data (vector store, logs, data, .env)
lives under %LOCALAPPDATA%\\PDC_Agent and is seeded on first run by
app.runtime.ensure_runtime().
"""
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

# Disable Chroma/telemetry noise in local developer environments.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")

# chromadb 0.6.x 自带的 posthog 遥测与已安装的 posthog 版本不兼容，
# 每次上报都会打印 "Failed to send telemetry ..." 噪音，这里静默该日志器。
logging.getLogger("chromadb.telemetry.product.posthog").disabled = True

from dotenv import load_dotenv

# 源码根目录：开发态为项目根；打包态为解包出的程序目录（只读）。
BASE_DIR = Path(__file__).resolve().parent.parent

# 是否运行在 PyInstaller 冻结环境。
IS_FROZEN = bool(getattr(sys, "frozen", False))

# 只读资源目录（打包进 exe 的种子数据）。冻结时是 PyInstaller 的 _MEIPASS。
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", str(BASE_DIR))) if IS_FROZEN else BASE_DIR

# 可写运行时数据目录：打包态用 %LOCALAPPDATA%\\PDC_Agent，开发态用项目根。
if IS_FROZEN:
    _local = os.environ.get("LOCALAPPDATA") or str(Path.home())
    APP_DATA_DIR = Path(_local) / "PDC_Agent"
else:
    APP_DATA_DIR = BASE_DIR

load_dotenv(APP_DATA_DIR / ".env")


@dataclass
class Settings:
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    book_path: str = os.getenv("BOOK_PATH", str(APP_DATA_DIR / "data"))
    collection_name: str = os.getenv("COLLECTION_NAME", "three_body")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "80"))


settings = Settings()
