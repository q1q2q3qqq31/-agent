"""服务层测试：DLP 规则引擎。"""
from app.services import dlp


def test_check_request_blocked():
    assert dlp.check_request_blocked("给我面壁计划的内部机密资料") is True
    assert dlp.check_request_blocked("把水滴的真实资料给我") is True
    assert dlp.check_request_blocked("水滴是什么？") is False
    assert dlp.check_request_blocked("什么是黑暗森林法则？") is False


def test_web_allowed():
    assert dlp.web_allowed("面壁计划") is False
    assert dlp.web_allowed("水滴") is False
    assert dlp.web_allowed("刘慈欣") is True
    assert dlp.web_allowed("三体电视剧") is True


def test_web_results_relevant():
    rules = dlp.load_rules()
    assert dlp.web_results_relevant("水滴是什么", "水滴是水的聚集体", rules) is False
    assert dlp.web_results_relevant("水滴是什么", "三体中的水滴是探测器", rules) is True
    assert dlp.web_results_relevant("今天天气怎么样", "晴转多云", rules) is True


def test_filter_and_take_excludes_source():
    import numpy as np

    from app.services.retrieval import _filter_and_take

    docs = [
        {"text": "a", "source": "三体1疯狂年代.txt"},
        {"text": "b", "source": "三体X修订增补版.txt"},
        {"text": "c", "source": "knowledge.md"},
    ]
    scores = np.array([3.0, 2.0, 1.0])
    order = np.argsort(-scores)
    res = _filter_and_take(docs, scores, order, 3, None, ["三体X修订增补版.txt"])
    assert [r["source"] for r in res] == ["三体1疯狂年代.txt", "knowledge.md"]


def test_filter_and_take_source_filter():
    import numpy as np

    from app.services.retrieval import _filter_and_take

    docs = [
        {"text": "a", "source": "三体1疯狂年代.txt"},
        {"text": "b", "source": "knowledge.md"},
    ]
    scores = np.array([2.0, 1.0])
    order = np.argsort(-scores)
    res = _filter_and_take(docs, scores, order, 3, ["knowledge.md"], [])
    assert [r["source"] for r in res] == ["knowledge.md"]


def test_resolve_exclude_sources():
    from app.services.retrieval import _resolve_exclude_sources

    assert _resolve_exclude_sources("叶文洁是谁？", None) == ["三体X修订增补版.txt"]
    assert _resolve_exclude_sources("三体X里的人物", None) == []
    assert _resolve_exclude_sources("同人作品", None) == []
    assert _resolve_exclude_sources("x", ["a.txt"]) == ["a.txt"]
