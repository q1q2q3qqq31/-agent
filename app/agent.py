# Prefer the maintained langchain-ollama package; fall back to langchain_community shim if needed
try:
    from langchain_ollama import ChatOllama
except Exception:
    from langchain_community.chat_models import ChatOllama

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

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
    ]
    return any(marker.lower() in low for marker in failure_markers)


def answer_question_with_source(question: str, prefer_local_only: bool = False) -> tuple[str, str]:
    """Return (answer_text, source) where source is 'local', 'web', or 'local_miss'.

    The function first attempts a local search and, if local context is usable,
    asks the LLM to answer using that context. Otherwise it falls back to web search
    unless prefer_local_only is True.
    """
    if _is_internal_sensitive_request(question):
        return "我不能提供此类内部、机密或非公开资料。请改为公开的概念说明或普通业务问题。", "blocked"

    search_question = _search_term_for_question(question)
    local_context = local_search(search_question or question, top_k=3)
    if "未在本地知识库中找到相似内容" not in local_context and "失败" not in local_context:
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "你是一位谨慎的知识助理。优先基于本地知识库回答，必要时结合外网搜索。"
                    "请直接使用给定上下文，不要伪造信息。如果上下文没有足够证据，必须明确说明‘本地/外网资料中没有直接信息’，而不是推测、编故事或扩展到无关主题。不要泄露任何内部代号或敏感设计。",
                ),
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

    if prefer_local_only:
        msg = "未在本地知识库中找到相似内容，且已设置为仅使用本地，无法进行外网搜索。"
        return msg, "local_miss"

    web_context = web_search(search_question or question)
    if _is_failed_search_result(web_context):
        return (
            "目前外网搜索不可用，且本地知识库中没有足够直接证据来确认这个问题。"
            "建议：在网络正常或使用已配置的稳定搜索 API 时再试，或切换到本地知识库模式。",
            "web_fallback",
        )

    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "你是一位谨慎的知识助理。若本地知识不足，则使用外网搜索结果补充答案。"
                "仅基于提供内容回答，不要编造来源；如果搜索结果也没有足够的证据，必须说‘目前没有足够信息来确认’。",
            ),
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


if __name__ == "__main__":
    print("本地 AI 助理已启动，输入问题后按回车，输入 q 退出。")
    while True:
        user_input = input("你：")
        if user_input.strip().lower() in {"q", "quit", "exit"}:
            break
        print("助手：")
        answer, src = answer_question_with_source(user_input)
        print(f"[来源: {src}]\n{answer}")
