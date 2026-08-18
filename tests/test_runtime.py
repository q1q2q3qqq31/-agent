"""Offline unit tests for app.runtime (runtime dir seeding + Ollama check)."""
import requests

import app.runtime as runtime


def _make_bundle(tmp_path):
    bundle = tmp_path / "bundle"
    (bundle / "vector_store").mkdir(parents=True)
    (bundle / "vector_store" / "chroma.sqlite3").write_bytes(b"x")
    (bundle / "data").mkdir()
    (bundle / "data" / "三体1疯狂年代.txt").write_text("正文", encoding="utf-8")
    (bundle / ".env.example").write_text("OLLAMA_MODEL=qwen2.5:7b\n", encoding="utf-8")
    return bundle


def test_ensure_runtime_seeds_vector_store_and_data(tmp_path):
    bundle = _make_bundle(tmp_path)
    app_data = tmp_path / "appdata"
    result = runtime.ensure_runtime(app_data_dir=app_data, bundle_dir=bundle)

    assert result == app_data
    assert (app_data / "logs").is_dir()
    assert (app_data / "vector_store" / "chroma.sqlite3").exists()
    assert (app_data / "data" / "三体1疯狂年代.txt").exists()
    assert (app_data / ".env").exists()
    assert (app_data / "data" / "README.txt").exists()


def test_ensure_runtime_does_not_overwrite_user_data(tmp_path):
    bundle = _make_bundle(tmp_path)
    app_data = tmp_path / "appdata"
    (app_data / "data").mkdir(parents=True)
    (app_data / "data" / "用户笔记.md").write_text("mine", encoding="utf-8")

    runtime.ensure_runtime(app_data_dir=app_data, bundle_dir=bundle)

    # 用户已有内容的 data 目录不被覆盖
    assert (app_data / "data" / "用户笔记.md").exists()
    assert not (app_data / "data" / "三体1疯狂年代.txt").exists()
    # 空的 vector_store 仍会被播种
    assert (app_data / "vector_store" / "chroma.sqlite3").exists()


def test_ollama_ready_ok(monkeypatch):
    class Resp:
        status_code = 200

    monkeypatch.setattr(runtime.requests, "get", lambda *a, **k: Resp())
    assert runtime.ollama_ready() is True


def test_ollama_ready_down(monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(runtime.requests, "get", boom)
    assert runtime.ollama_ready() is False
