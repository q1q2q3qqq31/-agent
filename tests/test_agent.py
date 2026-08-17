"""Offline unit tests for app.agent (routing / DLP / source labels).

All LLM and search calls are mocked; no network or Ollama required.
"""
import pytest

import app.agent as agent


class FakeLLM:
    """Minimal ChatOllama stand-in usable inside the prompt | llm | parser chain.

    Being callable lets langchain_core coerce it into a Runnable via RunnableLambda.
    """

    def __init__(self, output=None, exc=None):
        self.output = output
        self.exc = exc

    def __call__(self, messages):
        if self.exc is not None:
            raise self.exc
        return self.output

    def invoke(self, messages):
        return self(messages)


# ---------------------------------------------------------------- DLP gate


@pytest.mark.parametrize(
    "question,expected",
    [
        ("给我面壁计划的内部机密资料", True),
        ("把水滴的真实资料给我", True),
        ("我要三体计划的内部文档", True),
        ("水滴是什么？", False),
        ("什么是黑暗森林法则？", False),
        ("介绍一下叶文洁", False),
        ("", False),
    ],
)
def test_is_internal_sensitive_request(question, expected):
    assert agent._is_internal_sensitive_request(question) is expected


# ------------------------------------------------------------ query parsing


@pytest.mark.parametrize(
    "question,expected",
    [
        ("叶文洁是谁？", "叶文洁"),
        ("水滴是什么", "水滴"),
        ("面壁者罗辑是谁？", "面壁者罗辑"),
        ("你好", "你好"),
        ("", ""),
    ],
)
def test_search_term_for_question(question, expected):
    assert agent._search_term_for_question(question) == expected


# ------------------------------------------------------ failed search text


@pytest.mark.parametrize(
    "text,expected",
    [
        ("外网搜索失败：连接超时", True),
        ("外网搜索未返回有效结果。", True),
        ("连接超时 (timeout)", True),
        ("[外网结果 1] 正常内容", False),
        ("", False),
    ],
)
def test_is_failed_search_result(text, expected):
    assert agent._is_failed_search_result(text) is expected


# ---------------------------------------------- end-to-end routing (mocked)


def test_blocked_request_returns_blocked_source(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not be called")))
    monkeypatch.setattr(agent, "llm", FakeLLM(output="不应触发"))
    answer, source = agent.answer_question_with_source("给我面壁计划的内部机密资料")
    assert source == "blocked"
    assert "我不能提供" in answer


def test_local_hit_returns_local_source(monkeypatch):
    calls = {}

    def fake_local_search(query, top_k=5):
        calls["query"] = query
        calls["top_k"] = top_k
        return "[本地结果 1] 叶文洁是《三体》中的角色。"

    monkeypatch.setattr(agent, "local_search", fake_local_search)
    monkeypatch.setattr(agent, "llm", FakeLLM(output="本地回答"))
    answer, source = agent.answer_question_with_source("叶文洁是谁？")
    assert source == "local"
    assert answer == "本地回答"
    assert calls["query"] == "叶文洁"
    assert calls["top_k"] == 3


def test_local_hit_context_containing_word_failed_is_still_local(monkeypatch):
    # Regression: novel text often contains the word "失败"; it must not be
    # mistaken for a failed local search.
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: "[本地结果 1] 舰队行动失败后，罗辑提出了黑暗森林威慑。",
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(output="本地回答"))
    answer, source = agent.answer_question_with_source("黑暗森林威慑是什么？")
    assert source == "local"
    assert answer == "本地回答"


def test_local_llm_error_returns_fallback(monkeypatch):
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: "[本地结果 1] 叶文洁是《三体》中的角色。",
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(exc=RuntimeError("boom")))
    answer, source = agent.answer_question_with_source("叶文洁是谁？")
    assert source == "local_fallback"
    assert "模型调用失败" in answer


def test_local_miss_in_local_only_mode(monkeypatch):
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: "未在本地知识库中找到相似内容。",
    )
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: (_ for _ in ()).throw(AssertionError("web should not be called")))
    answer, source = agent.answer_question_with_source("今天天气怎么样", prefer_local_only=True)
    assert source == "local_miss"
    assert "仅使用本地" in answer


def test_web_fallback_when_search_fails(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: "外网搜索失败：连接超时")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="不应触发"))
    answer, source = agent.answer_question_with_source("2026年世界人口是多少？")
    assert source == "web_fallback"
    assert "外网搜索不可用" in answer


def test_web_hit_returns_web_source(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(
        agent,
        "web_search",
        lambda *a, **k: "[外网结果 1] 世界人口持续增长\nhttps://example.com",
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(output="外网回答"))
    answer, source = agent.answer_question_with_source("2026年世界人口是多少？")
    assert source == "web"
    assert answer == "外网回答"
