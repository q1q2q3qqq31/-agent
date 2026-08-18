"""Runtime bootstrap: seed writable user data from bundled resources."""
import shutil
from pathlib import Path

import requests

from app.config import APP_DATA_DIR, BUNDLE_DIR, settings

RUNTIME_SUBDIRS = ("vector_store", "logs", "data")
SEED_DIRS = ("vector_store", "data")


def ensure_runtime(app_data_dir: Path | None = None, bundle_dir: Path | None = None) -> Path:
    """Create the writable runtime dir and seed bundled data on first launch.

    Optional overrides (used by tests) default to the app-level paths.
    """
    app_data_dir = Path(app_data_dir or APP_DATA_DIR)
    bundle_dir = Path(bundle_dir or BUNDLE_DIR)

    for name in RUNTIME_SUBDIRS:
        (app_data_dir / name).mkdir(parents=True, exist_ok=True)

    for name in SEED_DIRS:
        dest = app_data_dir / name
        src = bundle_dir / name
        # 仅当目标为空时复制种子数据，避免覆盖用户已导入/修改的内容
        if src.is_dir() and not any(dest.iterdir()):
            _copy_tree(src, dest)

    env_path = app_data_dir / ".env"
    if not env_path.exists():
        example = bundle_dir / ".env.example"
        if example.exists():
            shutil.copy2(example, env_path)
        else:
            env_path.write_text(
                "OLLAMA_MODEL=qwen2.5:7b\n"
                "OLLAMA_BASE_URL=http://localhost:11434\n"
                "EMBEDDING_MODEL=nomic-embed-text\n"
                f"BOOK_PATH={app_data_dir / 'data'}\n"
                "COLLECTION_NAME=three_body\n"
                "TAVILY_API_KEY=\n"
                "CHUNK_SIZE=500\n"
                "CHUNK_OVERLAP=80\n",
                encoding="utf-8",
            )

    readme = app_data_dir / "data" / "README.txt"
    if not readme.exists():
        readme.write_text(
            "本目录存放本地知识库资料（.txt/.md）。\n"
            "打包内置了《三体》正文（个人学习使用）。\n"
            "如需扩充：把更多文本文件放进来，然后在界面「知识库管理」里导入或重建。\n",
            encoding="utf-8",
        )
    return app_data_dir


def _copy_tree(src: Path, dest: Path) -> None:
    try:
        shutil.copytree(src, dest, dirs_exist_ok=True)
    except Exception:
        pass


def ollama_ready(timeout: float = 3.0) -> bool:
    """True if a local Ollama server answers on the configured base URL."""
    url = settings.ollama_base_url.rstrip("/") + "/api/tags"
    try:
        resp = requests.get(url, timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False
