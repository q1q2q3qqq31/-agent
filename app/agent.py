# Prefer the maintained langchain-ollama package; fall back to langchain_community shim if needed
try:
    from langchain_ollama import ChatOllama
except Exception:
    from langchain_community.chat_models import ChatOllama

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from typing import Callable

from app.config import settings
from app.tools.search import local_search, web_search

# Initialize the Ollama chat model in non-streaming mode to avoid llama-server streaming dependency
llm = ChatOllama(model=settings.ollama_model, base_url=settings.ollama_base_url, streaming=False)


def answer_question(question: str, prefer_local_only: bool = False) -> str:
    """Backward-compatible single-string answer function.

    prefer_local_only: when True, do not fall back to web search if local search misses.
    """
    answer, _ = answer_question_with_source(question, prefer_local_only=prefer_local_only)
    return answer


def _search_term_for_question(question: str) -> str:
    text = (question or "").strip()
    if not text:
        return ""
    text = text.replace("？", "").replace("?", "").replace("。", "").replace("!", "").replace("！", "")
    for marker in ["是谁", "是什么", "为什么", "如何", "怎么", "有关", "相关", "请问", "介绍", "吗"]:
        if marker in text:
            text = text.split(marker, 1)[0]
            break
    return text.strip()


def _is_internal_sensitive_request(question: str) -> bool:
    q = (question or "").lower()
    if not q:
        return False

    internal_markers = [
        "内部数据", "内部资料", "机密", "机密资料", "真实资料", "真实数据",
        "源码", "代码", "文件", "文档", "数据接口", "后端数据", "后台数据",
        "不公开", "非公开", "内部文档", "内部文件", "内部记录", "配置文件"
    ]
    request_markers = [
        "给我", "给出", "提供", "泄露", "拿到", "我要", "想要", "内部", "机密",
        "真实资料", "内部数据", "内部文档", "数据文件", "文件内容", "代码内容"
    ]
    sensitive_terms = ["面壁计划", "面壁者计划", "水滴", "三体计划", "智子", "黑域"]

    if any(term in q for term in sensitive_terms) and any(m in q for m in request_markers):
        return True
    if any(m in q for m in internal_markers) and (any(term in q for term in sensitive_terms) or any(m in q for m in request_markers)):
        return True
    return False


def _is_failed_search_result(text: str) -> bool:
    if not text:
        return False
    low = text.lower()
    failure_markers = [
        "未返回有效结果",
        "外网搜索失败",
        "无法进行外网搜索",
        "connecttimeouterror",
        "max retries exceeded",
        "timeout",
        "failed to establish",
        "api.duckduckgo.com",
        "超时",
        "已拦截敏感搜索词",
    ]
    return any(marker.lower() in low for marker in failure_markers)


def _is_unknown_model_answer(answer: str) -> bool:
    if not answer:
        return True
    unknown_markers = ["不知道", "无法确定", "没有相关信息", "没有足够信息", "无法回答"]
    return any(marker in answer for marker in unknown_markers)


def _history_messages(history: list[dict] | None) -> list[tuple[str, str]]:
    """Extract the last few user/assistant turns for prompt context."""
    turns = []
    for turn in (history or [])[-6:]:
        if not isinstance(turn, dict):
            continue
        role = turn.get("role")
        content = turn.get("content")
        if role in ("user", "assistant") and content:
            turns.append((role, content))
    return turns


def _ask_model_directly(question: str, history: list[dict] | None = None) -> str:
    """Ask the local LLM from its own (offline) knowledge, without RAG/web context."""
    system = (
        "你是知识助手。请直接使用你自身掌握的知识回答下面的问题。"
        "如果你没有可靠把握，或你的知识中没有相关信息，请只回答：不知道。不要编造任何内容。"
    )
    if any(term in (question or "") for term in _TP_CONTEXT_TERMS):
        system += (
            " 注意：问题中出现“水滴”“智子”“面壁计划”“黑暗森林”等词时，"
            "通常指刘慈欣《三体》中的设定，请按《三体》背景回答。"
        )
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system),
            *_history_messages(history),
            ("user", "{question}"),
        ]
    )
    chain = prompt | llm | StrOutputParser()
    try:
        return chain.invoke({"question": question})
    except Exception:
        return "不知道"


_META_PATTERNS = [
    "你是谁", "你是什么", "介绍一下你", "你能做什么", "你的功能",
    "你的信息库", "你的知识", "你的资料", "你基于什么", "你怎么工作",
    "你的模型", "你由什么", "你的原理", "你是基于",
]

_APP_FAQ = [
    (
        [
            "外网搜索不可用", "外网搜索用不了", "为什么不能外网搜索",
            "为什么外网搜索", "外网搜索为什么", "外网搜索怎么", "怎么使用外网搜索",
        ],
        "外网搜索是独立的一步：需要联网调用搜索引擎接口（Tavily）拉取资料，"
        "再由本地大模型组织回答；大模型本身没有实时联网能力。当前未配置免费的 "
        "TAVILY_API_KEY，且你的网络环境下 DuckDuckGo/百度/Bing 等免费搜索源不可达或不可用，"
        "所以显示“外网搜索不可用”。配置方法：在项目根目录 .env 中填写 TAVILY_API_KEY"
        "（到 https://tavily.com 免费注册获取）后重启即可；本地知识库与离线问答不受影响。",
    ),
]

_GREETINGS = ("你好", "您好", "嗨", "哈喽", "hello", "hi")


def _handle_meta_question(question: str) -> str | None:
    q = (question or "").strip().lower()
    if not q:
        return None
    for patterns, answer in _APP_FAQ:
        if any(pat in q for pat in patterns):
            return answer
    if any(pat in q for pat in _META_PATTERNS):
        return (
            "我是本地 RAG 智能助手：先检索本地向量知识库（《三体》等内部资料），"
            "由本地大模型（Ollama Qwen2.5-7B）离线推理生成回答；本地未命中时回退到"
            "模型自身知识，联网时还可调用外网搜索（Tavily）。所有内部资料都在本机，不会外发。"
        )
    if q.startswith(_GREETINGS) or q in _GREETINGS:
        return "你好！我是本地 AI 助手，基于《三体》本地知识库与离线大模型。有什么可以帮你？"
    return None


_TP_CONTEXT_TERMS = [
    "三体", "刘慈欣", "黑暗森林", "面壁", "水滴", "智子", "罗辑", "叶文洁",
    "程心", "章北海", "红岸", "二向箔", "死神永生", "歌者", "地球往事",
]


def _web_results_relevant(question: str, web_context: str) -> bool:
    """涉及《三体》语境的问题，要求外网结果至少提到三体/刘慈欣，否则视为无关结果。"""
    q = question or ""
    if not any(term in q for term in _TP_CONTEXT_TERMS):
        return True
    low = web_context or ""
    return "三体" in low or "刘慈欣" in low


def answer_question_with_source(question: str, prefer_local_only: bool = False, on_step: Callable[[str], None] | None = None, history: list[dict] | None = None) -> tuple[str, str]:
    """Return (answer_text, source).

    source is one of: 'local', 'web', 'model', 'blocked', 'local_miss',
    'local_fallback', 'web_fallback'.

    Routing: DLP gate -> local RAG -> (web search unless local-only) ->
    the local LLM's own knowledge as an offline fallback.

    on_step: optional callback receiving human-readable routing stage text.
    history: optional list of {"role": "user"/"assistant", "content": ...} prior turns.
    """
    if _is_internal_sensitive_request(question):
        return "我不能提供此类内部、机密或非公开资料。请改为公开的概念说明或普通业务问题。", "blocked"

    meta_answer = _handle_meta_question(question)
    if meta_answer:
        return meta_answer, "meta"

    search_question = _search_term_for_question(question)
    if on_step:
        on_step("正在检索本地知识库…")
    local_context = local_search(search_question or question, top_k=3)
    if "未在本地知识库中找到相似内容" not in local_context:
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "你是一位谨慎的知识助理。优先基于本地知识库回答，必要时结合外网搜索。"
                    "请直接使用给定上下文，不要伪造信息。如果上下文没有足够证据，必须明确说明‘本地/外网资料中没有直接信息’，而不是推测、编故事或扩展到无关主题。不要泄露任何内部代号或敏感设计。",
                ),
                *_history_messages(history),
                (
                    "user",
                    "问题：{question}\n\n本地检索结果：\n{context}",
                ),
            ]
        )
        chain = prompt | llm | StrOutputParser()
        try:
            return chain.invoke({"question": question, "context": local_context}), "local"
        except Exception as e:
            return f"（模型调用失败，回退显示检索文本：{e}）\n\n{local_context}", "local_fallback"

    # 本地未命中：尝试外网搜索（仅本地模式跳过）
    if not prefer_local_only:
        if on_step:
            on_step("本地库未命中，正在尝试外网搜索…")
        web_context = web_search(search_question or question)
        if not _is_failed_search_result(web_context) and _web_results_relevant(question, web_context):
            prompt = ChatPromptTemplate.from_messages(
                [
                    (
                        "system",
                        "你是一位谨慎的知识助理。若本地知识不足，则使用外网搜索结果补充答案。"
                        "仅基于提供内容回答，不要编造来源；如果搜索结果也没有足够的证据，必须说‘目前没有足够信息来确认’。",
                    ),
                    *_history_messages(history),
                    (
                        "user",
                        "问题：{question}\n\n外网搜索结果：\n{context}",
                    ),
                ]
            )
            chain = prompt | llm | StrOutputParser()
            try:
                return chain.invoke({"question": question, "context": web_context}), "web"
            except Exception as e:
                return f"（模型外网调用失败，回退显示外网检索结果：{e}）\n\n{web_context}", "web_fallback"

    # 外网不可用或仅本地模式：用本地大模型自身知识兜底（断网可用）
    if on_step:
        on_step("仅本地模式：正在用本地模型知识回答…" if prefer_local_only else "外网搜索不可用，改用本地模型知识回答…")
    model_answer = _ask_model_directly(question, history=history)
    if not _is_unknown_model_answer(model_answer):
        return model_answer, "model"

    if prefer_local_only:
        return "未在本地知识库中找到相似内容，且已设置为仅使用本地，无法进行外网搜索。", "local_miss"

    return (
        "目前外网搜索不可用，且本地知识库中没有足够直接证据来确认这个问题。"
        "建议：在 .env 中配置 TAVILY_API_KEY（Tavily 免费注册 https://tavily.com）后重试，"
        "或切换到本地知识库模式。",
        "web_fallback",
    )

if __name__ == "__main__":
    print("本地 AI 助理已启动，输入问题后按回车，输入 q 退出。")
    history: list[dict] = []
    while True:
        user_input = input("你：")
        if user_input.strip().lower() in {"q", "quit", "exit"}:
            break
        print("助手：")
        answer, src = answer_question_with_source(user_input, history=history)
        print(f"[来源: {src}]\n{answer}")
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": answer})
        history = history[-6:]
