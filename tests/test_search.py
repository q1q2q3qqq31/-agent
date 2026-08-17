"""Offline unit tests for app.tools.search (local retrieval + web gate)."""
import pytest

from app.tools import search


# ---------------------------------------------------------------- tokenizer


def test_tokenize_splits_cjk_and_latin():
    assert search._tokenize("叶文洁 是谁 ABC123") == ["叶文洁", "是谁", "abc123"]


# ------------------------------------------------------------ query overlap


@pytest.mark.parametrize(
    "query,text,expected",
    [
        ("叶文洁是谁", "叶文洁是谁", True),
        ("三体", "《三体》是科幻小说", True),
        ("叶文洁", "叶文洁", True),
        ("汪淼", "叶文洁", False),
        ("", "叶文洁", False),
    ],
)
def test_has_query_overlap(query, text, expected):
    assert search._has_query_overlap(query, text) is expected


# ------------------------------------------------------ primary term parsing


@pytest.mark.parametrize(
    "query,expected",
    [
        ("叶文洁是谁？", "叶文洁"),
        ("黑暗森林法则是什么？", "黑暗森林法则"),
        ("面壁者罗辑是谁？", "面壁者罗辑"),
        ("什么是黑暗森林法则？", "黑暗森林法则"),
        ("什么是三体？", "三体"),
        ("介绍一下罗辑", "罗辑"),
        ("请问叶文洁是谁？", "叶文洁"),
        ("随便聊聊", "随便聊聊"),
    ],
)
def test_extract_primary_terms(query, expected):
    assert search._extract_primary_terms(query) == expected


# ---------------------------------------------------- fallback local search


def _write_corpus(tmp_path):
    corpus = tmp_path / "corpus.txt"
    corpus.write_text(
        "叶文洁是《三体》中的角色。\n\n罗辑是面壁者之一。\n\n"
        "黑暗森林法则揭示了宇宙文明间的猜疑链。",
        encoding="utf-8",
    )
    return corpus


def test_fallback_local_search_hits_by_substring(tmp_path, monkeypatch):
    _write_corpus(tmp_path)
    monkeypatch.setattr(search.settings, "book_path", str(tmp_path))
    result = search._fallback_local_search("叶文洁是谁", top_k=3)
    assert "[本地结果 1]" in result
    assert "叶文洁" in result


def test_fallback_local_search_what_is_form(tmp_path, monkeypatch):
    _write_corpus(tmp_path)
    monkeypatch.setattr(search.settings, "book_path", str(tmp_path))
    result = search._fallback_local_search("什么是黑暗森林法则", top_k=3)
    assert "[本地结果 1]" in result
    assert "黑暗森林法则" in result


def test_fallback_local_search_miss(tmp_path, monkeypatch):
    _write_corpus(tmp_path)
    monkeypatch.setattr(search.settings, "book_path", str(tmp_path))
    result = search._fallback_local_search("完全不存在的内容xyz", top_k=3)
    assert result == "未在本地知识库中找到相似内容。"


# ---------------------------------------------------- web sensitive gate


@pytest.mark.parametrize(
    "query,expected",
    [
        ("面壁计划", True),
        ("水滴", True),
        ("黑暗森林法则是什么", False),
    ],
)
def test_web_search_intercepts_sensitive_terms(query, expected):
    result = search.web_search(query)
    is_intercepted = "已拦截敏感搜索词" in result
    assert is_intercepted is expected


@pytest.mark.parametrize(
    "query,expected",
    [
        ("面壁计划是什么", True),
        ("水滴的介绍", True),
        ("面壁计划", False),
    ],
)
def test_is_public_definition_query(query, expected):
    assert search._is_public_definition_query(query) is expected


# ------------------------------------------------- duckduckgo failure path


def test_duckduckgo_search_returns_failure_on_network_error(monkeypatch):
    import requests

    def fake_get(*args, **kwargs):
        raise requests.exceptions.ConnectTimeout("simulated timeout")

    monkeypatch.setattr(search.requests, "get", fake_get)
    result = search._duckduckgo_search("测试", max_results=3, proxies=None)
    assert result.startswith("外网搜索失败：")
    assert "DuckDuckGo" in result


# ------------------------------------------- web fallback chain (mocked)


class _FakeResp:
    def __init__(self, text=""):
        self.text = text

    def raise_for_status(self):
        return None


BAIDU_HTML = """<html><body>
<div class="result c-container" id="1">
<h3 class="c-title t"><a href="https://example.com/a">三体作者是刘慈欣</a></h3>
<div class="c-abstract">刘慈欣是中国著名科幻作家，著有《三体》三部曲。</div>
</div>
<div class="result c-container" id="2">
<h3 class="c-title t"><a href="https://example.com/b">三体三部曲简介</a></h3>
<div class="c-abstract">《三体》系列讲述地球文明与三体文明的较量。</div>
</div>
</body></html>"""


def test_baidu_search_parses_results(monkeypatch):
    monkeypatch.setattr(search.requests, "get", lambda *a, **k: _FakeResp(BAIDU_HTML))
    result = search._baidu_search("三体的作者是谁", max_results=2)
    assert "[外网结果 1]" in result
    assert "三体作者是刘慈欣" in result
    assert "https://example.com/a" in result
    assert "[外网结果 2]" in result


def test_web_search_falls_back_to_baidu_when_ddg_fails(monkeypatch):
    monkeypatch.setattr(search, "_duckduckgo_search", lambda *a, **k: "外网搜索失败：timeout")
    monkeypatch.setattr(search, "_baidu_search", lambda *a, **k: "[外网结果 1] 刘慈欣三体\n中文结果\nhttps://example.com")
    result = search.web_search("三体的作者是谁")
    assert "[外网结果 1]" in result
    assert "刘慈欣" in result


def test_web_search_failure_when_all_backends_fail(monkeypatch):
    monkeypatch.setattr(search, "_duckduckgo_search", lambda *a, **k: "外网搜索未返回有效结果。")
    monkeypatch.setattr(search, "_baidu_search", lambda *a, **k: "外网搜索（百度）失败：timeout")
    result = search.web_search("三体的作者是谁")
    assert result.startswith("外网搜索失败：")
    assert "百度" in result


def test_web_search_uses_tavily_when_key_configured(monkeypatch):
    monkeypatch.setattr(search.settings, "tavily_api_key", "fake-key")
    monkeypatch.setattr(search, "_tavily_search", lambda *a, **k: "[外网结果 1] Tavily 结果\nhttps://example.com")
    monkeypatch.setattr(
        search,
        "_duckduckgo_search",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("ddg should not be called")),
    )
    result = search.web_search("三体的作者是谁")
    assert "Tavily 结果" in result
