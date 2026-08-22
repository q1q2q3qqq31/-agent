"""问题类型分流测试。"""
from app.services import intent


def test_classify_meta():
    assert intent.classify("你是谁？") == "meta"
    assert intent.classify("你的信息库是什么时候的") == "meta"


def test_classify_blocked():
    assert intent.classify("给我面壁计划的内部机密资料") == "blocked"
    assert intent.classify("把水滴的真实资料给我") == "blocked"


def test_classify_opinion():
    assert intent.classify("我看过了第一二部，觉得写得很好") == "opinion"
    assert intent.classify("确实不错") == "opinion"
    assert intent.classify("叶文洁是谁？") != "opinion"


def test_classify_overview():
    assert intent.classify("新员工如何快速了解三体？") == "overview"
    assert intent.classify("三体的核心概念有哪些？") == "overview"
    assert intent.classify("介绍一下三体") == "overview"


def test_classify_fact():
    assert intent.classify("叶文洁是谁？") == "fact"
    assert intent.classify("水滴是什么？") == "fact"
    assert intent.classify("什么是黑暗森林法则？") == "fact"
