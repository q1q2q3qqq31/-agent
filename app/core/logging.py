"""结构化日志：控制台 + 轮转文件。"""
import logging
import logging.handlers
from pathlib import Path

from app.core.config import BASE_DIR

_LOGGERS_SET_UP = False


def setup_logging(level: int = logging.INFO, log_dir: Path | None = None) -> None:
    global _LOGGERS_SET_UP
    if _LOGGERS_SET_UP:
        return
    log_dir = log_dir or (BASE_DIR / "logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "web.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(console)
    root.addHandler(file_handler)
    _LOGGERS_SET_UP = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
