"""RAG 服务意图分支测试（注入 Fake LLM/Retriever，不触网）。"""
from app.services.rag import RagService


class FakeLLM:
    def __init__(self):
        self.calls = []

    def stream_chat(self, messages, system=None):
        self.calls.append({"system": system})
        yield "回答"

    def chat(self, messages, system=None):
        self.calls.append({"system": system})
        return "回答"


class FakeRetriever:
    def __init__(self, hits=None, raise_on_search=False):
        self.hits = hits or [{"text": "《三体》是刘慈欣的作品。", "source": "knowledge.md", "score": 0.9}]
        self.raise_on_search = raise_on_search

    def search(self, query, **kwargs):
        if self.raise_on_search:
            raise AssertionError("opinion 分支不应触发检索")
        return self.hits


def _collect(gen):
    return list(gen)


def test_overview_branch_uses_overview_prompt():
    llm = FakeLLM()
    svc = RagService(llm=llm, retriever=FakeRetriever())
    events = _collect(svc.stream_answer("新员工如何快速了解三体？"))
    assert llm.calls and llm.calls[-1]["system"]
    assert "入职引导" in llm.calls[-1]["system"]
    done = [e for e in events if e["type"] == "done"][0]
    assert done["sources"] == [
        {
            "file": "knowledge.md",
            "label": "入门知识",
            "snippet": "《三体》是刘慈欣的作品。",
            "full": "《三体》是刘慈欣的作品。",
        }
    ]


def test_opinion_branch_no_retrieval():
    llm = FakeLLM()
    svc = RagService(llm=llm, retriever=FakeRetriever(raise_on_search=True))
    events = _collect(svc.stream_answer("我看过了第一二部，觉得写得很好"))
    assert llm.calls and llm.calls[-1]["system"]
    assert "回应对方" in llm.calls[-1]["system"]
    done = [e for e in events if e["type"] == "done"][0]
    assert done["source"] == "chat"


def test_fact_branch_uses_fact_prompt():
    llm = FakeLLM()
    svc = RagService(llm=llm, retriever=FakeRetriever())
    _collect(svc.stream_answer("叶文洁是谁？"))
    assert llm.calls and llm.calls[-1]["system"]
    assert "先直接给出结论" in llm.calls[-1]["system"]
