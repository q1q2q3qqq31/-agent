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
        ("已拦截敏感搜索词：该词属于内部代号", True),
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
    monkeypatch.setattr(agent, "llm", FakeLLM(output="不知道"))
    answer, source = agent.answer_question_with_source("今天天气怎么样", prefer_local_only=True)
    assert source == "local_miss"
    assert "仅使用本地" in answer


def test_web_fallback_when_search_fails(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: "外网搜索失败：连接超时")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="不知道"))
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


# ---------------------------------- offline model-knowledge fallback


def test_model_knowledge_fallback_in_local_only_mode(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(
        agent,
        "web_search",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("web should not be called")),
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(output="《三体》的作者是刘慈欣。"))
    answer, source = agent.answer_question_with_source("三体的作者是谁", prefer_local_only=True)
    assert source == "model"
    assert "刘慈欣" in answer


def test_model_knowledge_fallback_after_web_fail(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: "外网搜索失败：timeout")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="刘慈欣是中国科幻作家。"))
    answer, source = agent.answer_question_with_source("三体的作者是谁")
    assert source == "model"
    assert "刘慈欣" in answer


def test_model_unknown_still_returns_web_fallback(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: "外网搜索失败：timeout")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="不知道"))
    answer, source = agent.answer_question_with_source("2026年世界人口是多少？")
    assert source == "web_fallback"


# ---------------------------------- decision-path on_step callback


def test_on_step_callback_local_path(monkeypatch):
    steps = []
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "[本地结果 1] 叶文洁是《三体》中的角色。")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="本地回答"))
    agent.answer_question_with_source("叶文洁是谁？", on_step=steps.append)
    assert any("检索本地知识库" in s for s in steps)


def test_on_step_callback_web_path(monkeypatch):
    steps = []
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "web_search", lambda *a, **k: "[外网结果 1] 世界人口增长\nhttps://example.com")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="外网回答"))
    agent.answer_question_with_source("2026年世界人口是多少？", on_step=steps.append)
    assert any("尝试外网搜索" in s for s in steps)


def test_on_step_callback_model_path(monkeypatch):
    steps = []
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "llm", FakeLLM(output="刘慈欣是中国科幻作家。"))
    agent.answer_question_with_source("三体的作者是谁", prefer_local_only=True, on_step=steps.append)
    assert any("本地模型知识" in s for s in steps)


# ---------------------------------- quality fixes (meta / relevance)


def test_meta_question_returns_meta_source(monkeypatch):
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("meta question should not search")),
    )
    answer, source = agent.answer_question_with_source("你是谁？")
    assert source == "meta"
    assert "本地 RAG" in answer


@pytest.mark.parametrize(
    "question,web,expected",
    [
        ("人类第一次面对水滴是什么样的", "[外网结果 1] 水滴是自然界水的聚集体", False),
        ("水滴是什么", "[外网结果 1] 三体中的水滴是强互作用力探测器", True),
        ("三体的作者是谁", "[外网结果 1] 刘慈欣，中国科幻作家", True),
        ("今天天气怎么样", "[外网结果 1] 晴转多云", True),
    ],
)
def test_web_results_relevant(question, web, expected):
    assert agent._web_results_relevant(question, web) is expected


def test_web_irrelevant_results_fall_to_model(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(
        agent,
        "web_search",
        lambda *a, **k: "[外网结果 1] 水滴是自然界中水的聚集体\nhttps://example.com",
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(output="三体中的水滴是强互作用力探测器。"))
    answer, source = agent.answer_question_with_source("人类第一次面对水滴是什么样的")
    assert source == "model"
    assert "强互作用力" in answer


def test_sensitive_term_web_result_is_intercepted_and_falls_to_model(monkeypatch):
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(
        agent,
        "web_search",
        lambda *a, **k: "已拦截敏感搜索词：该词属于内部代号",
    )
    monkeypatch.setattr(agent, "llm", FakeLLM(output="《三体》中的水滴是三体文明发射的强互作用力探测器。"))
    answer, source = agent.answer_question_with_source("水滴是什么？")
    assert source == "model"
    assert "水滴" in answer



def test_ask_model_directly_adds_tp_hint_for_codenames(monkeypatch):
    class RecordingLLM:
        def __init__(self):
            self.messages = None

        def __call__(self, messages):
            self.messages = messages
            return "回答"

    rec = RecordingLLM()
    monkeypatch.setattr(agent, "llm", rec)

    def system_of(msgs):
        msgs = msgs.to_messages() if hasattr(msgs, "to_messages") else msgs
        return msgs[0].content if hasattr(msgs[0], "content") else str(msgs[0])

    agent._ask_model_directly("水滴是什么")
    assert "《三体》" in system_of(rec.messages)

    rec.messages = None
    agent._ask_model_directly("今天天气怎么样")
    assert "《三体》" not in system_of(rec.messages)



# ---------------------------------- multi-turn history


def test_history_included_in_local_prompt(monkeypatch):
    class RecordingLLM:
        def __init__(self):
            self.messages = None

        def __call__(self, messages):
            self.messages = messages
            return "本地回答"

    rec = RecordingLLM()
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "[本地结果 1] 叶文洁是《三体》中的角色。")
    monkeypatch.setattr(agent, "llm", rec)
    history = [
        {"role": "user", "content": "刚才问的水滴是什么"},
        {"role": "assistant", "content": "水滴是三体文明的探测器。"},
    ]
    agent.answer_question_with_source("那它有多强？", history=history)

    msgs = rec.messages.to_messages() if hasattr(rec.messages, "to_messages") else rec.messages
    contents = [m.content for m in msgs]
    assert any("刚才问的水滴是什么" in c for c in contents)
    assert any("那它有多强？" in c for c in contents)


def test_history_included_in_model_prompt(monkeypatch):
    class RecordingLLM:
        def __init__(self):
            self.messages = None

        def __call__(self, messages):
            self.messages = messages
            return "三体中的水滴是探测器。"

    rec = RecordingLLM()
    monkeypatch.setattr(agent, "local_search", lambda *a, **k: "未在本地知识库中找到相似内容。")
    monkeypatch.setattr(agent, "llm", rec)
    history = [
        {"role": "user", "content": "水滴是什么"},
        {"role": "assistant", "content": "是探测器"},
    ]
    agent.answer_question_with_source("它有多大？", prefer_local_only=True, history=history)

    msgs = rec.messages.to_messages() if hasattr(rec.messages, "to_messages") else rec.messages
    contents = [m.content for m in msgs]
    assert any("水滴是什么" in c for c in contents)
    assert any("它有多大？" in c for c in contents)


def test_history_ignores_invalid_turns():
    history = [
        {"role": "system", "content": "不该出现"},
        {"role": "user", "content": "有效问题"},
        {"role": "assistant", "content": "有效回答"},
        {"role": "user", "content": ""},
        "not-a-dict",
    ]
    turns = agent._history_messages(history)
    assert turns == [("user", "有效问题"), ("assistant", "有效回答")]



def test_app_faq_web_search_unavailable(monkeypatch):
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("faq question should not search")),
    )
    answer, source = agent.answer_question_with_source("为什么说外网搜索不可用？")
    assert source == "meta"
    assert "TAVILY_API_KEY" in answer


def test_greeting_returns_meta(monkeypatch):
    monkeypatch.setattr(
        agent,
        "local_search",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("greeting should not search")),
    )
    answer, source = agent.answer_question_with_source("你好")
    assert source == "meta"
    assert "有什么可以帮你" in answer
