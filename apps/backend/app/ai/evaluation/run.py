import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.ai.evaluation.metrics import hit_at_k, recall_at_k, reciprocal_rank
from app.ai.rag import _models, retrieve
from app.core.db import SessionLocal
from app.models import User

DATASET = Path(__file__).with_name("questions.json")
K_VALUES = (1, 3, 5)
MRR_K = 5


def _unique(items: list[str]) -> list[str]:
    """Убирает повторы, сохраняя порядок: один документ/страница считается один раз."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _rank(expected: str, ranked: list[str]) -> int | None:
    rr = reciprocal_rank({expected}, ranked[:MRR_K])
    return round(1 / rr) if rr else None


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * percentile)))
    return ordered[index]


async def evaluate(student_login: str) -> dict:
    cases = json.loads(DATASET.read_text(encoding="utf-8"))
    results = []

    # Прогреваем модели вне замера, чтобы cold start не попадал в latency первого вопроса.
    _models()

    async with SessionLocal() as db:
        student = await db.scalar(select(User).where(User.username == student_login))
        if student is None:
            raise RuntimeError(f"Пользователь {student_login!r} не найден; сначала запустите seed.")

        for case in cases:
            metrics: dict = {}
            sources = await retrieve(db, student, case["question"], metrics=metrics)
            ranked_docs = _unique([source.source for source in sources])
            ranked_pages = _unique([f"{source.source}#p{source.page}" for source in sources])

            expected_doc = case["expected_source"]
            expected_page = case.get("expected_page")
            expected_page_key = (
                f"{expected_doc}#p{expected_page}" if expected_page is not None else None
            )

            row = {
                "id": case.get("id", case["question"]),
                "question": case["question"],
                "expected_source": expected_doc,
                "expected_page": expected_page,
                "doc_rank": _rank(expected_doc, ranked_docs),
                "page_rank": _rank(expected_page_key, ranked_pages) if expected_page_key else None,
                "retrieval_ms": metrics.get("retrieval_ms"),
                "retrieved": [
                    {
                        "source": source.source,
                        "page": source.page,
                        "score": round(source.score, 4),
                    }
                    for source in sources
                ],
            }
            row["_ranked_docs"] = ranked_docs
            row["_ranked_pages"] = ranked_pages
            results.append(row)

    doc_hits = {
        str(k): _mean([
            hit_at_k({row["expected_source"]}, row["_ranked_docs"], k) for row in results
        ])
        for k in K_VALUES
    }
    doc_mrr = _mean([
        reciprocal_rank({row["expected_source"]}, row["_ranked_docs"][:MRR_K]) for row in results
    ])
    doc_recall_at_5 = _mean([
        recall_at_k({row["expected_source"]}, row["_ranked_docs"], MRR_K) for row in results
    ])

    page_rows = [row for row in results if row["expected_page"] is not None]
    page_hits = {
        str(k): _mean([
            hit_at_k(
                {f"{row['expected_source']}#p{row['expected_page']}"},
                row["_ranked_pages"],
                k,
            )
            for row in page_rows
        ])
        for k in K_VALUES
    }
    page_mrr = _mean([
        reciprocal_rank(
            {f"{row['expected_source']}#p{row['expected_page']}"},
            row["_ranked_pages"][:MRR_K],
        )
        for row in page_rows
    ])

    for row in results:
        row.pop("_ranked_docs")
        row.pop("_ranked_pages")

    latencies = [row["retrieval_ms"] for row in results if row["retrieval_ms"] is not None]
    return {
        "questions": len(results),
        "k_values": list(K_VALUES),
        "mrr_k": MRR_K,
        "hit_at_k": doc_hits,
        "recall_at_5": doc_recall_at_5,
        "mrr": doc_mrr,
        "page_evaluated": len(page_rows),
        "page_hit_at_k": page_hits,
        "page_mrr": page_mrr,
        "avg_retrieval_ms": round(_mean(latencies), 1),
        "median_retrieval_ms": round(_percentile(latencies, 0.5), 1),
        "p95_retrieval_ms": round(_percentile(latencies, 0.95), 1),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Оценка RAG-поиска Campus Assistant: Hit@k и MRR по документам и страницам."
    )
    parser.add_argument("--student", default="student", help="Логин студента, от имени которого идёт поиск.")
    parser.add_argument("--output", type=Path, default=None, help="Куда сохранить JSON с результатами.")
    args = parser.parse_args()
    report = asyncio.run(evaluate(args.student))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(f"Сохранено: {args.output}")
        print(json.dumps({key: value for key, value in report.items() if key != "cases"}, ensure_ascii=False, indent=2))
    else:
        print(text)


if __name__ == "__main__":
    main()
