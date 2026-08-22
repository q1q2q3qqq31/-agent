"""Web 服务 API 测试（独立 SQLite + 依赖覆盖，不依赖 Ollama）。"""
import pytest
from fastapi.testclient import TestClient

from app.web.api import chat as chat_api
from app.web.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth(client, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.fixture(scope="module")
def admin_token(client) -> str:
    return _auth(client, "admin", "admin123")["access_token"]


@pytest.fixture(scope="module")
def user_token(client) -> str:
    client.post("/api/auth/register", json={"username": "alice", "password": "secret123"})
    return _auth(client, "alice", "secret123")["access_token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_register_duplicate_and_login(client):
    res = client.post("/api/auth/register", json={"username": "bob", "password": "secret123"})
    assert res.status_code == 201
    res = client.post("/api/auth/register", json={"username": "bob", "password": "secret123"})
    assert res.status_code == 409
    res = client.post("/api/auth/login", json={"username": "bob", "password": "wrong"})
    assert res.status_code == 401
    res = client.post("/api/auth/login", json={"username": "bob", "password": "secret123"})
    assert res.status_code == 200
    assert "access_token" in res.json()


def test_admin_bootstrap(client, admin_token):
    res = client.get("/api/auth/me", headers=_headers(admin_token))
    assert res.status_code == 200
    assert res.json()["role"] == "admin"


def test_kb_requires_admin(client, user_token, admin_token, monkeypatch):
    import app.web.api.kb as kb_api

    monkeypatch.setattr(kb_api, "kb_list", lambda: {"a.md": 2, "b.txt": 3})
    assert client.get("/api/kb", headers=_headers(user_token)).status_code == 403
    res = client.get("/api/kb", headers=_headers(admin_token))
    assert res.status_code == 200
    assert len(res.json()) == 2


class FakeRag:
    def stream_answer(self, question, history=None, prefer_local_only=False):
        yield {"type": "status", "text": "正在检索本地知识库…"}
        yield {"type": "delta", "text": "《三体》的作者是刘慈欣。"}
        yield {"type": "done", "source": "local", "answer": "《三体》的作者是刘慈欣。"}


def test_chat_stream_and_persist(client, admin_token):
    app.dependency_overrides[chat_api.get_rag] = lambda: FakeRag()
    try:
        res = client.post(
            "/api/chat",
            headers=_headers(admin_token),
            json={"question": "三体的作者是谁？"},
        )
        assert res.status_code == 200
        assert "text/event-stream" in res.headers["content-type"]
        body = res.text
        assert "data: " in body
        assert '"source": "local"' in body
        assert '"type": "conv"' in body

        convs = client.get("/api/conversations", headers=_headers(admin_token)).json()
        assert len(convs) == 1
        cid = convs[0]["id"]
        msgs = client.get(f"/api/conversations/{cid}", headers=_headers(admin_token)).json()
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert msgs[-1]["source"] == "local"
    finally:
        app.dependency_overrides.pop(chat_api.get_rag, None)


def test_audit_admin_only(client, user_token, admin_token):
    assert client.get("/api/audit", headers=_headers(user_token)).status_code == 403
    res = client.get("/api/audit", headers=_headers(admin_token))
    assert res.status_code == 200
    actions = [a["action"] for a in res.json()]
    assert "chat.ask" in actions


def test_chat_requires_auth(client):
    res = client.post("/api/chat", json={"question": "hi"})
    assert res.status_code == 401


def _sse_events(body: str) -> list:
    import json

    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_chat_followup_same_conversation(client, admin_token):
    app.dependency_overrides[chat_api.get_rag] = lambda: FakeRag()
    try:
        r1 = client.post("/api/chat", headers=_headers(admin_token), json={"question": "第一个问题"})
        assert r1.status_code == 200
        events = _sse_events(r1.text)
        convs = [e for e in events if e["type"] == "conv"]
        assert convs and convs[0]["id"]
        cid = convs[0]["id"]
        assert convs[0]["title"] == "第一个问题"

        # 追问必须复用同一会话，而不是新建
        r2 = client.post(
            "/api/chat",
            headers=_headers(admin_token),
            json={"question": "那它为什么", "conversation_id": cid},
        )
        assert r2.status_code == 200
        convs2 = [e for e in _sse_events(r2.text) if e["type"] == "conv"]
        assert convs2[0]["id"] == cid

        msgs = client.get(f"/api/conversations/{cid}", headers=_headers(admin_token)).json()
        assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
        assert msgs[0]["content"] == "第一个问题"
        assert msgs[2]["content"] == "那它为什么"
    finally:
        app.dependency_overrides.pop(chat_api.get_rag, None)


def test_fmt_sources_dedup_labels_snippets():
    from app.services.rag import _fmt_sources

    hits = [
        {"source": "三体2黑暗森林.txt", "text": "罗辑是面壁者。\n第二行。"},
        {"source": "三体2黑暗森林.txt", "text": "同一文件的第二条，应被去重"},
        {"source": "读后感-07-知乎专栏-黑暗森林法则批评.md", "text": "批评正文"},
        {"source": "knowledge.md", "text": "入门知识包"},
        {"source": "别的.md", "text": "其他资料"},
    ]
    out = _fmt_sources(hits)
    assert [o["file"] for o in out] == [
        "三体2黑暗森林.txt",
        "读后感-07-知乎专栏-黑暗森林法则批评.md",
        "knowledge.md",
        "别的.md",
    ]
    assert out[0]["label"] == "正文"
    assert out[0]["snippet"] == "罗辑是面壁者。 第二行。"
    assert out[1]["label"] == "读后感"
    assert out[2]["label"] == "入门知识"
    assert out[3]["label"] == "资料"
    assert all(o["full"] for o in out)
