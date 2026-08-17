import os
import re
from pathlib import Path

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")

import requests
from langchain_chroma import Chroma
try:
    from langchain_ollama import OllamaEmbeddings
except Exception:
    # Fallback for environments that still use the langchain_community shim
    from langchain_community.embeddings import OllamaEmbeddings

from app.config import BASE_DIR, settings


def _http_proxies() -> dict | None:
    proxies: dict[str, str] = {}
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        value = os.environ.get(key)
        if not value:
            continue
        scheme = "http" if key.lower().startswith("http") else "https"
        proxies[scheme] = value
    return proxies or None


def _tokenize(text: str):
    return re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", text.lower())


def _extract_primary_terms(query: str) -> str:
    candidate = (query or "").strip()
    # 先去掉开头的疑问/请求引导词，避免"什么是X"被切出空串导致本地检索未命中
    for prefix in (
        "什么是", "什么叫做", "什么叫", "什么", "介绍一下", "介绍下",
        "请问", "告诉我", "解释一下", "解释下", "说一说", "说说",
    ):
        if candidate.startswith(prefix):
            candidate = candidate[len(prefix):]
            break
    markers = ["是谁", "是什么", "什么", "为什么", "怎么", "如何", "有关", "相关", "吗", "请问", "介绍", "和三体有关吗", "三体有关吗"]
    for marker in markers:
        if marker in candidate:
            candidate = candidate.split(marker, 1)[0]
            break
    candidate = candidate.replace("？", "").replace("?", "").replace("。", "").replace("!", "").replace("！", "").strip()
    return candidate


def _has_query_overlap(query: str, text: str) -> bool:
    query_tokens = set(_tokenize(query))
    text_tokens = set(_tokenize(text))
    if not query_tokens:
        return False
    return bool(query_tokens & text_tokens)


def _fallback_local_search(query: str, top_k: int = 5) -> str:
    """Pure-text fallback for local retrieval when the Ollama embedding backend is unavailable.

    It scans the text corpus files and ranks chunks by keyword overlap, which keeps the app useful
    even when the vector store cannot be built because the local Ollama runtime is incomplete.
    """
    target = Path(settings.book_path)
    if not target.exists():
        return "未在本地知识库中找到相似内容。"

    primary_query = _extract_primary_terms(query)
    if not primary_query:
        return "未在本地知识库中找到相似内容。"

    query_tokens = set(_tokenize(primary_query))
    if not query_tokens:
        return "未在本地知识库中找到相似内容。"

    candidates = []
    for path in sorted(target.rglob("*.txt")):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except Exception:
            try:
                text = path.read_text(encoding="gbk")
            except Exception:
                continue

        blocks = re.split(r"\n\s*\n+|\r\n\s*\r\n+", text)
        for block in blocks:
            cleaned = block.strip()
            if not cleaned:
                continue
            tokens = set(_tokenize(cleaned))
            if not tokens:
                continue
            overlap = len(query_tokens & tokens)
            if overlap == 0 and primary_query.lower() not in cleaned.lower():
                continue
            score = overlap * 2 + (1 if primary_query.lower() in cleaned.lower() else 0)
            candidates.append((score, cleaned))

    if not candidates:
        return "未在本地知识库中找到相似内容。"

    candidates.sort(key=lambda x: x[0], reverse=True)
    blocks = []
    for idx, (_, text) in enumerate(candidates[:top_k], start=1):
        blocks.append(f"[本地结果 {idx}] {text[:1200]}")
    return "\n\n---\n\n".join(blocks)


def _get_vector_store() -> Chroma:
    embeddings = OllamaEmbeddings(model=settings.embedding_model, base_url=settings.ollama_base_url)
    return Chroma(
        persist_directory=str(BASE_DIR / "vector_store"),
        embedding_function=embeddings,
        collection_name=settings.collection_name,
    )


def local_search(query: str, top_k: int = 5) -> str:
    """Local retrieval with a relevance gate.

    Use the vector store, but discard results that do not share direct tokens with the question.
    This keeps valid entity queries like '叶文洁' working while preventing out-of-domain guesses like
    '三角洲乌鲁鲁' from getting unrelated Three-Body chunks and being misinterpreted by the LLM.
    """
    main_query = _extract_primary_terms(query)
    try:
        vector_store = _get_vector_store()
        docs = vector_store.similarity_search(query, k=top_k)
        relevant_docs = [doc for doc in docs if _has_query_overlap(main_query, doc.page_content)]
        if relevant_docs:
            blocks = []
            for idx, doc in enumerate(relevant_docs, start=1):
                text = doc.page_content.strip().replace("\n", " ")
                blocks.append(f"[本地结果 {idx}] {text[:1200]}")
            return "\n\n---\n\n".join(blocks)
        return _fallback_local_search(query, top_k=top_k)
    except Exception:
        return _fallback_local_search(query, top_k=top_k)


def _is_public_definition_query(query: str) -> bool:
    q = (query or "").lower().strip()
    if not q:
        return False
    public_markers = [
        "什么是", "是什么", "定义", "概念", "介绍", "简介", "说明", "解释",
        "告诉我", "请问", "是谁", "怎么理解", "相关是什么", "是什么意思"
    ]
    return any(marker in q for marker in public_markers)


def _search_returned_results(text: str) -> bool:
    """True if a web-search backend returned actual results rather than a failure."""
    if not text:
        return False
    return not (text.startswith("外网搜索") and ("失败" in text or "未返回有效结果" in text))


def _tavily_search(query: str, max_results: int = 5, proxies: dict | None = None) -> str:
    try:
        response = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.tavily_api_key,
                "query": query,
                "max_results": max_results,
                "include_answer": True,
                "include_raw_content": False,
            },
            timeout=20,
            proxies=proxies,
        )
        response.raise_for_status()
        items = response.json().get("results", [])
        if not items:
            return "外网搜索（Tavily）未返回有效结果。"
        blocks = []
        for idx, item in enumerate(items[:max_results], start=1):
            title = item.get("title") or item.get("name") or "无标题"
            snippet = item.get("content") or item.get("snippet") or "无摘要"
            url = item.get("url") or ""
            blocks.append(f"[外网结果 {idx}] {title}\n{snippet}\n{url}")
        return "\n\n---\n\n".join(blocks)
    except Exception as exc:  # pragma: no cover - runtime guard
        return f"外网搜索（Tavily）失败：{exc}"


def _baidu_search(query: str, max_results: int = 5, proxies: dict | None = None) -> str:
    """Baidu web search without an API key (works in mainland China)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        response = requests.get(
            "https://www.baidu.com/s",
            params={"wd": query},
            headers=headers,
            timeout=15,
            proxies=proxies,
        )
        response.raise_for_status()
        html = response.text
        # Baidu lists results under <h3> title anchors; split on <h3> to isolate each result.
        chunks = re.split(r"<h3[^>]*>", html)
        results = []
        for chunk in chunks[1:]:
            m = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.S)
            if not m:
                continue
            url = m.group(1)
            title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            if not title or not url.startswith("http"):
                continue
            body = re.sub(r"<[^>]+>", " ", chunk)
            body = re.sub(r"\s+", " ", body).strip()
            snippet = body.replace(title, "", 1).strip()[:180]
            results.append((title, url, snippet))
            if len(results) >= max_results:
                break
        if not results:
            return "外网搜索（百度）未返回有效结果。"
        blocks = [f"[外网结果 {i}] {title}\n{snippet}\n{url}" for i, (title, url, snippet) in enumerate(results, 1)]
        return "\n\n---\n\n".join(blocks)
    except Exception as exc:  # pragma: no cover - runtime guard
        return f"外网搜索（百度）失败：{exc}"


def web_search(query: str, max_results: int = 5) -> str:
    """External web search.

    Priority order:
    1) Tavily API if TAVILY_API_KEY is configured in settings.
    2) DuckDuckGo Instant Answer API (no API key required).
    3) Baidu web search (no API key required; works in mainland China).

    Returns a readable concatenation of results or a failure string.
    """
    sensitive_words = ["面壁计划", "面壁者计划", "水滴"]
    if any(word in query for word in sensitive_words) and not _is_public_definition_query(query):
        return "已拦截敏感搜索词，建议改用更安全的公开关键词进行搜索。"

    proxies = _http_proxies()
    notes = []

    if settings.tavily_api_key:
        tavily_result = _tavily_search(query, max_results=max_results, proxies=proxies)
        if _search_returned_results(tavily_result):
            return tavily_result
        notes.append("Tavily 未返回结果")

    ddg_result = _duckduckgo_search(query, max_results=max_results, proxies=proxies)
    if _search_returned_results(ddg_result):
        return ddg_result
    notes.append("DuckDuckGo 不可用")

    baidu_result = _baidu_search(query, max_results=max_results, proxies=proxies)
    if _search_returned_results(baidu_result):
        return baidu_result
    notes.append("百度未返回结果")

    return "外网搜索失败：" + "；".join(notes) + "，请检查网络或稍后重试。"

def _duckduckgo_search(query: str, max_results: int = 5, proxies: dict | None = None) -> str:
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=12,
            proxies=proxies,
        )
        resp.raise_for_status()
        data = resp.json()

        parts = []
        abstract = data.get("AbstractText") or ""
        if abstract:
            parts.append(f"摘要: {abstract}")
            if data.get("AbstractURL"):
                parts.append(f"来源: {data.get('AbstractURL')}")

        related = data.get("RelatedTopics", [])
        count = 0
        for item in related:
            if count >= max_results:
                break
            if isinstance(item, dict) and "Text" in item:
                parts.append(f"[结果 {count+1}] {item['Text']}")
                count += 1
            elif isinstance(item, dict) and "Topics" in item:
                for sub in item.get("Topics", []):
                    if count >= max_results:
                        break
                    if isinstance(sub, dict) and "Text" in sub:
                        parts.append(f"[结果 {count+1}] {sub['Text']}")
                        count += 1

        if not parts:
            return "外网搜索未返回有效结果。"

        return "\n\n---\n\n".join(parts)
    except Exception as exc:
        return f"外网搜索失败：{exc}（尝试使用 DuckDuckGo Instant Answer API）"

