"""RAG 服务：意图分流 → DLP → 检索 → 外网 → 模型兜底，输出流式事件。"""
from collections.abc import Iterator
from typing import Any

from app.agent import _handle_meta_question
from app.core.config import get_settings
from app.services import dlp
from app.services.intent import classify
from app.services.llm import OllamaLLM
from app.services.retrieval import HybridRetriever
from app.tools.search import web_search

SYSTEM_FACT = (
    "你是一位谨慎的知识助理。先直接给出结论，再用本地知识库依据支撑，要点不超过 3 个，"
    "不要罗列检索片段。如果上下文没有足够证据，必须明确说明‘本地/外网资料中没有直接信息’，"
    "而不是推测、编故事或扩展到无关主题。不要泄露任何内部代号或敏感设计。"
    "如果用户在对话中已经说明读过/知道某些内容，请基于其进度回答，不要重复。"
)
SYSTEM_OVERVIEW = (
    "你是企业入职引导助手。用户希望快速了解《三体》（内部学习资料）。"
    "请给出导览式回答，按这个结构：1) 一句话概括；2) 建议的学习顺序（先看什么→再看什么）；"
    "3) 3~5 个核心术语；4) 常见问答。控制在 300 字以内，语气像同事带新人，"
    "不要罗列检索片段。如果用户在对话中已说明读过部分内容，请基于其进度调整（跳过已读，补充缺失）。"
)
SYSTEM_CHAT = (
    "你是友好的本地知识助手。用户正在表达感受或闲聊。请先真诚回应对方的感受/观点，"
    "再视情况补充 1~2 句与《三体》或本项目相关的内容。不要检索、不要罗列，保持简短自然。"
)
SYSTEM_WEB = (
    "你是一位谨慎的知识助理。若本地知识不足，则使用外网搜索结果补充答案。"
    "仅基于提供内容回答，不要编造来源；先给结论再给依据。"
    "如果用户在对话中已说明读过/知道某些内容，请基于其进度回答，不要重复。"
)
SYSTEM_DIRECT = (
    "你是知识助手。请直接使用你自身掌握的知识回答下面的问题。"
    "如果你没有可靠把握，或你的知识中没有相关信息，请只回答：不知道。不要编造任何内容。"
)

_FAIL_MARKERS = ["未返回有效结果", "外网搜索失败", "无法进行外网搜索", "已拦截敏感搜索词", "timeout", "超时"]
_UNKNOWN_MARKERS = ["不知道", "无法确定", "没有相关信息", "没有足够信息", "无法回答"]


def _is_failed(text: str) -> bool:
    return not text or any(m in text for m in _FAIL_MARKERS)


def _is_unknown(text: str) -> bool:
    return not text or any(m in text for m in _UNKNOWN_MARKERS)


def _history_messages(history: list[dict] | None) -> list[dict]:
    turns = []
    for turn in (history or [])[-6:]:
        if not isinstance(turn, dict):
            continue
        role = turn.get("role")
        content = turn.get("content")
        if role in ("user", "assistant") and content:
            turns.append({"role": role, "content": content})
    return turns


def _fmt_hits(hits: list[dict]) -> str:
    return "\n\n---\n\n".join(
        f"[本地结果 {i}] {h['text'][:1200]}" for i, h in enumerate(hits, 1)
    )

def _source_label(source: str) -> str:
    """Map a knowledge source file name to a human-friendly type label."""
    name = (source or "").lower()
    if name.endswith(".txt"):
        return "正文"
    if name.startswith("读后感"):
        return "读后感"
    if name == "knowledge.md":
        return "入门知识"
    return "资料"


def _fmt_sources(hits: list[dict]) -> list[dict]:
    """Structured, per-file deduplicated source cards for the UI.

    Returns [{file, label, snippet, full}, ...]; one entry per source file
    (first hit wins), with a short snippet and the full matched chunk.
    """
    seen: set[str] = set()
    out: list[dict] = []
    for h in hits:
        src = h.get("source") or ""
        if not src or src in seen:
            continue
        seen.add(src)
        text = (h.get("text") or "").replace("\n", " ").strip()
        out.append(
            {
                "file": src,
                "label": _source_label(src),
                "snippet": text[:120],
                "full": text[:500],
            }
        )
    return out



class RagService:
    def __init__(
        self,
        settings: Any | None = None,
        llm: Any | None = None,
        retriever: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm = llm or OllamaLLM(self.settings)
        self.retriever = retriever or HybridRetriever(self.settings)

    def stream_answer(
        self,
        question: str,
        history: list[dict] | None = None,
        prefer_local_only: bool = False,
    ) -> Iterator[dict]:
        """产出事件：{"type": "status"|"delta"|"done", ...}，done 事件带 sources。"""
        intent = classify(question, history)

        if intent == "meta":
            yield {"type": "done", "source": "meta", "answer": _handle_meta_question(question), "sources": []}
            return
        if intent == "blocked":
            yield {
                "type": "done",
                "source": "blocked",
                "answer": "我不能提供此类内部、机密或非公开资料。请改为公开的概念说明或普通业务问题。",
                "sources": [],
            }
            return
        if intent == "opinion":
            yield {"type": "status", "text": "正在回复…"}
            messages = _history_messages(history) + [{"role": "user", "content": question}]
            yield from self._stream_llm(messages, SYSTEM_CHAT, "chat")
            return
        if intent == "overview":
            yield {"type": "status", "text": "正在生成入门导览…"}
            hits = self.retriever.search(question, source_filter=["knowledge.md"])
            if not hits:
                hits = self.retriever.search(question)
            context = _fmt_hits(hits) if hits else "（本地暂未检索到入门资料，请基于你的知识给出导览。）"
            messages = _history_messages(history) + [
                {"role": "user", "content": f"问题：{question}\n\n本地检索结果：\n{context}"}
            ]
            yield from self._stream_llm(messages, SYSTEM_OVERVIEW, "local", sources=_fmt_sources(hits))
            return

        # fact：本地优先，未命中走外网，再兜底模型自身知识
        yield {"type": "status", "text": "正在检索本地知识库…"}
        hits = self.retriever.search(question)
        if hits:
            messages = _history_messages(history) + [
                {"role": "user", "content": f"问题：{question}\n\n本地检索结果：\n{_fmt_hits(hits)}"}
            ]
            yield from self._stream_llm(messages, SYSTEM_FACT, "local", sources=_fmt_sources(hits))
            return

        if not prefer_local_only:
            yield {"type": "status", "text": "本地库未命中，正在尝试外网搜索…"}
            web = web_search(question)
            if not _is_failed(web) and dlp.web_results_relevant(question, web):
                messages = _history_messages(history) + [
                    {"role": "user", "content": f"问题：{question}\n\n外网搜索结果：\n{web}"}
                ]
                yield from self._stream_llm(messages, SYSTEM_WEB, "web")
                return

        yield {
            "type": "status",
            "text": "仅本地模式：正在用本地模型知识回答…"
            if prefer_local_only
            else "外网搜索不可用，改用本地模型知识回答…",
        }
        system = SYSTEM_DIRECT
        if any(t in (question or "") for t in dlp.load_rules().get("tp_context_terms", [])):
            system += (
                " 注意：问题中出现“水滴”“智子”“面壁计划”“黑暗森林”等词时，"
                "通常指刘慈欣《三体》中的设定，请按《三体》背景回答。"
            )
        messages = _history_messages(history) + [{"role": "user", "content": question}]
        answer = self.llm.chat(messages, system=system)
        if _is_unknown(answer):
            if prefer_local_only:
                yield {
                    "type": "done",
                    "source": "local_miss",
                    "answer": "未在本地知识库中找到相似内容，且已设置为仅使用本地，无法进行外网搜索。",
                    "sources": [],
                }
            else:
                yield {
                    "type": "done",
                    "source": "web_fallback",
                    "answer": (
                        "目前外网搜索不可用，且本地知识库中没有足够直接证据来确认这个问题。"
                        "建议：在 .env 配置 TAVILY_API_KEY（Tavily 免费注册 https://tavily.com）后重试，"
                        "或切换到本地模式。"
                    ),
                    "sources": [],
                }
            return
        yield {"type": "done", "source": "model", "answer": answer, "sources": []}

    def _stream_llm(
        self,
        messages: list[dict],
        system: str,
        source: str,
        sources: list[dict] | None = None,
    ) -> Iterator[dict]:
        buffer: list[str] = []
        for delta in self.llm.stream_chat(messages, system=system):
            buffer.append(delta)
            yield {"type": "delta", "text": delta}
        yield {"type": "done", "source": source, "answer": "".join(buffer), "sources": sources or []}

    def answer(self, question: str, history: list[dict] | None = None, prefer_local_only: bool = False):
        events = list(self.stream_answer(question, history, prefer_local_only))
        done = [e for e in events if e["type"] == "done"]
        if not done:
            return "", "error"
        return done[-1]["answer"], done[-1]["source"]
