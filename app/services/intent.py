"""问题类型分流：规则式、确定性、可测试。

intent ∈ {"meta", "blocked", "opinion", "overview", "fact"}
"""
from app.agent import _handle_meta_question
from app.services import dlp

OPINION_MARKERS = [
    "我觉得", "我认为", "我看过", "我看了", "写得好", "很好", "不错",
    "喜欢", "同意", "确实", "感谢", "谢谢", "厉害", "好看", "精彩",
]
OVERVIEW_MARKERS = [
    "如何了解", "怎么了解", "快速了解", "入门", "导览", "新手", "从哪开始",
    "先看什么", "先读什么", "怎么入门", "如何入门", "攻略", "路线",
    "总结", "概括", "整体介绍", "介绍一下三体", "三体讲的是什么",
    "核心概念有哪些", "有哪些核心概念", "主要讲什么", "简单介绍",
]


def classify(question: str, history: list[dict] | None = None) -> str:
    """返回 meta / blocked / opinion / overview / fact。"""
    q = (question or "").strip()
    if not q:
        return "fact"
    if _handle_meta_question(q):
        return "meta"
    if dlp.check_request_blocked(q):
        return "blocked"
    has_question_mark = ("?" in q) or ("？" in q)
    if not has_question_mark and any(m in q for m in OPINION_MARKERS):
        return "opinion"
    if any(m in q for m in OVERVIEW_MARKERS):
        return "overview"
    return "fact"
