"""pytest 全局配置：Web 测试使用独立 SQLite 与宽松限流。"""
import os
from pathlib import Path

_TEST_DB = Path(__file__).parent / "_test_web.db"
os.environ.setdefault("DB_URL", f"sqlite:///{_TEST_DB}")
os.environ.setdefault("RATE_LIMIT_LOGIN", "1000/minute")
os.environ.setdefault("RATE_LIMIT_CHAT", "1000/minute")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _clean_test_db():
    if _TEST_DB.exists():
        _TEST_DB.unlink()
    yield
