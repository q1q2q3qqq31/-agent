"""DLP 规则引擎：规则外置在 config/dlp_rules.json，支持拦截审计。"""
import json
from functools import lru_cache

from app.core.config import get_settings

DEFAULT_RULES = {
    "request_sensitive_terms": "面壁计划 面壁者计划 水滴 三体计划 智子 黑域".split(),
    "request_markers": (
        "给我 给出 提供 泄露 拿到 我要 想要 内部 机密 真实资料 内部数据 "
        "内部文档 数据文件 文件内容 代码内容"
    ).split(),
    "internal_markers": (
        "内部数据 内部资料 机密 机密资料 真实资料 真实数据 源码 代码 文件 文档 "
        "数据接口 后端数据 后台数据 不公开 非公开 内部文档 内部文件 内部记录 配置文件"
    ).split(),
    "web_sensitive_terms": (
        "面壁计划 面壁者计划 水滴 三体计划 智子 黑域 黑暗森林"
    ).split(),
    "tp_context_terms": (
        "三体 刘慈欣 黑暗森林 面壁 水滴 智子 罗辑 叶文洁 程心 章北海 "
        "红岸 二向箔 死神永生 歌者 地球往事"
    ).split(),
}


@lru_cache
def load_rules(path: str | None = None) -> dict:
    path = path or get_settings().dlp_rules_path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for key, value in DEFAULT_RULES.items():
            data.setdefault(key, value)
        return data
    except Exception:
        return {k: list(v) for k, v in DEFAULT_RULES.items()}


def check_request_blocked(text: str, rules: dict | None = None) -> bool:
    """敏感索取类请求直接拦截。"""
    q = (text or "").lower()
    r = rules or load_rules()
    sensitive = r.get("request_sensitive_terms", [])
    markers = r.get("request_markers", [])
    internal = r.get("internal_markers", [])
    if any(t in q for t in sensitive) and any(m in q for m in markers):
        return True
    if any(m in q for m in internal) and (any(t in q for t in sensitive) or any(m in q for m in markers)):
        return True
    return False


def web_allowed(query: str, rules: dict | None = None) -> bool:
    """内部代号一律不进入外网搜索。"""
    q = query or ""
    r = rules or load_rules()
    return not any(t in q for t in r.get("web_sensitive_terms", []))


def web_results_relevant(question: str, context: str, rules: dict | None = None) -> bool:
    """涉及《三体》语境的问题，要求外网结果至少提到三体/刘慈欣。"""
    q = question or ""
    r = rules or load_rules()
    if not any(t in q for t in r.get("tp_context_terms", [])):
        return True
    low = context or ""
    return "三体" in low or "刘慈欣" in low
