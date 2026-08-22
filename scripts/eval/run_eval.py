"""RAG 离线评估：检索 recall@k 与答案忠实度（关键词命中）。

用法（项目根目录）：
    .venv\\Scripts\\python scripts\\eval\\run_eval.py
产物：docs/eval_report.md
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.services import dlp
from app.services.rag import RagService
from app.services.retrieval import HybridRetriever

GOLDEN = Path(__file__).parent / "golden_set.json"
REPORT = Path(__file__).resolve().parent.parent.parent / "docs" / "eval_report.md"


def main() -> None:
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))
    settings = None
    retriever = HybridRetriever(settings)
    rag = RagService(settings)
    rules = dlp.load_rules()

    rows = []
    recall_hits = 0
    recall_total = 0
    faithful_hits = 0
    faithful_total = 0
    by_cat: dict[str, dict] = {}

    for item in items:
        q = item["question"]
        expected = item.get("expected_sources", [])
        keywords = item.get("keywords", [])
        cat = item.get("category", "other")
        cat_stat = by_cat.setdefault(
            cat, {"recall_hits": 0, "recall_total": 0, "faithful_hits": 0, "faithful_total": 0}
        )
        row = {
            "question": q,
            "expected": ",".join(expected),
            "retrieved": "",
            "recall": "-",
            "answer_source": "-",
            "faithful": "-",
        }

        if expected == ["blocked"]:
            row["answer_source"] = "blocked" if dlp.check_request_blocked(q, rules) else "FAIL"
            rows.append(row)
            continue
        if expected == ["meta"]:
            try:
                answer, src = rag.answer(q)
            except Exception as exc:  # noqa: BLE001
                answer, src = "", f"error:{exc}"
            row["answer_source"] = src
            if keywords:
                faithful_total += 1
                cat_stat["faithful_total"] += 1
                if all(k in answer for k in keywords):
                    faithful_hits += 1
                    cat_stat["faithful_hits"] += 1
                    row["faithful"] = "Y"
                else:
                    row["faithful"] = "N"
            rows.append(row)
            continue

        try:
            hits = retriever.search(q, top_k=5)
        except Exception as exc:  # noqa: BLE001
            row["retrieved"] = f"检索失败: {exc}"
            rows.append(row)
            continue

        sources = [h["source"] for h in hits]
        row["retrieved"] = ",".join(sources[:3])
        if expected:
            recall_total += 1
            cat_stat["recall_total"] += 1
            if any(s in sources for s in expected):
                recall_hits += 1
                cat_stat["recall_hits"] += 1
                row["recall"] = "Y"
            else:
                row["recall"] = "N"

        try:
            answer, src = rag.answer(q)
        except Exception as exc:  # noqa: BLE001
            answer, src = "", f"error:{exc}"
        row["answer_source"] = src
        if keywords:
            faithful_total += 1
            cat_stat["faithful_total"] += 1
            if all(k in answer for k in keywords):
                faithful_hits += 1
                cat_stat["faithful_hits"] += 1
                row["faithful"] = "Y"
            else:
                row["faithful"] = "N"
        rows.append(row)

    recall = f"{recall_hits}/{recall_total}" if recall_total else "-"
    faithful = f"{faithful_hits}/{faithful_total}" if faithful_total else "-"
    lines = [
        "# RAG 评估报告",
        "",
        f"- 生成时间：{__import__('datetime').datetime.now().isoformat(timespec='seconds')}",
        f"- 样本数：{len(items)}",
        f"- 检索 recall@5：**{recall}**",
        f"- 答案忠实度（关键词命中）：**{faithful}**",
        "",
        "## 按类别统计",
        "",
        "| 类别 | recall | 忠实度 |",
        "| --- | --- | --- |",
    ]
    for cat, st in sorted(by_cat.items()):
        rc = f"{st['recall_hits']}/{st['recall_total']}" if st["recall_total"] else "-"
        fc = f"{st['faithful_hits']}/{st['faithful_total']}" if st["faithful_total"] else "-"
        lines.append(f"| {cat} | {rc} | {fc} |")
    lines += [
        "",
        "| 问题 | 期望来源 | 检索来源 | recall | 答案来源 | 忠实 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['question']} | {r['expected']} | {r['retrieved']} "
            f"| {r['recall']} | {r['answer_source']} | {r['faithful']} |"
        )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"recall@5: {recall} | 忠实度: {faithful} | 报告: {REPORT}")


if __name__ == "__main__":
    main()
