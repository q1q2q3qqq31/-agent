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


def test_has_query_overlap_falls_back_to_substring():
    # 中文整段连写：词元不重叠，但子串命中应视为相关
    assert search._has_query_overlap("三体的作者", "问：三体的作者是谁？答：刘慈欣。") is True
    assert search._has_query_overlap("汪淼", "叶文洁是《三体》中的角色") is False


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
        ("三体的作者是刘慈欣吗", "三体的作者"),
        ("罗辑是不是面壁者", "罗辑"),
        ("人类第一次面对水滴是什么样的", "人类第一次面对水滴"),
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
        ("黑暗森林法则是什么", True),
        ("三体计划", True),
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


def test_web_search_returns_ddg_results(monkeypatch):
    monkeypatch.setattr(search, "_duckduckgo_search", lambda *a, **k: "[外网结果 1] 刘慈欣三体\n中文结果\nhttps://example.com")
    result = search.web_search("三体的作者是谁")
    assert "[外网结果 1]" in result
    assert "刘慈欣" in result


def test_web_search_failure_mentions_tavily_guidance(monkeypatch):
    monkeypatch.setattr(search, "_duckduckgo_search", lambda *a, **k: "外网搜索未返回有效结果。")
    result = search.web_search("三体的作者是谁")
    assert result.startswith("外网搜索失败：")
    assert "TAVILY_API_KEY" in result
    assert "tavily.com" in result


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


def test_fallback_local_search_supports_md(tmp_path, monkeypatch):
    md = tmp_path / "knowledge.md"
    md.write_text("问：三体的作者是谁？ 答：刘慈欣。\n\n问：三体获过什么奖？ 答：雨果奖。", encoding="utf-8")
    monkeypatch.setattr(search.settings, "book_path", str(tmp_path))
    result = search._fallback_local_search("三体的作者是谁", top_k=3)
    assert "[本地结果 1]" in result
    assert "刘慈欣" in result

# ------------------------------------------------ Chinese compound matching


def test_has_query_overlap_compound_split():
    # 中文连写词："三体读后感" 应命中语料中的 "《三体》读后感"
    assert search._has_query_overlap("三体读后感", "科幻小说《三体》读后感") is True
    assert search._has_query_overlap("三体读后感", "黑暗森林法则是什么") is False


def test_fallback_local_search_compound(tmp_path, monkeypatch):
    corpus = tmp_path / "reviews.md"
    corpus.write_text(
        "# 科幻小说《三体》读后感\n\n作者：某人。这本书写得很精彩。",
        encoding="utf-8",
    )
    monkeypatch.setattr(search.settings, "book_path", str(tmp_path))
    result = search._fallback_local_search("有没有三体读后感", top_k=3)
    assert "[本地结果 1]" in result
    assert "读后感" in result


def test_has_query_overlap_phrase_bigram():
    # 中文短语与正文只共享字符二元组（"黑暗森林法则的批评" vs "黑暗森林理论"）也应视为相关
    assert search._has_query_overlap(
        "黑暗森林法则的批评有哪些",
        "黑暗森林理论本质上是一种虚构的宇宙环境下的社会达尔文主义",
    ) is True
    # 不相关的实体名仍不应误判
    assert search._has_query_overlap("汪淼", "叶文洁是《三体》中的角色") is False
