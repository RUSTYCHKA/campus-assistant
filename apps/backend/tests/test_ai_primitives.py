import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.ai import rag
from app.ai.cache import invalidate_answer_cache
from app.ai.evaluation.metrics import hit_at_k, recall_at_k, reciprocal_rank
from app.ai.graph import (
    _answer_cache_key,
    cache_history,
    citation_diagnostics,
    classify,
    history_messages,
    knowledge,
)
from app.ai.privacy import redact_personal_data
from app.ai.rag import citation_indices, citations_are_valid, chunk_text, document_accessible, reciprocal_rank_fusion
from app.models import Role


def test_document_admission_deadline_question_uses_knowledge_route():
    question = "Когда последний срок приема документов для общежития?"
    assert asyncio.run(classify({"question": question})) == {"route": "documents"}


def test_assignment_deadline_question_uses_dynamic_deadlines_route():
    question = "Какой срок сдачи лабораторной работы?"
    assert asyncio.run(classify({"question": question})) == {"route": "deadlines"}


def test_history_messages_preserve_database_roles():
    history = [
        {"role": "user", "content": "Вопрос"},
        {"role": "assistant", "content": "Ответ"},
    ]
    assert history_messages(history) == history


def test_cache_history_ignores_immediately_repeated_question_exchange():
    initial_history = [
        {"role": "user", "content": f"Вопрос {index}"}
        if index % 2 == 0 else {"role": "assistant", "content": f"Ответ {index}"}
        for index in range(8)
    ]
    repeated_question_history = [
        *initial_history,
        {"role": "user", "content": "Что такое ЦРС?"},
        {"role": "assistant", "content": "Это ответ [1]."},
    ]

    assert cache_history(repeated_question_history, "Что такое ЦРС?") == history_messages(initial_history)
    assert cache_history(repeated_question_history, "Что такое ЦРС? ") == history_messages(initial_history)
    user = SimpleNamespace(id=uuid4(), role=Role.student)
    assert _answer_cache_key({
        "question": "Что такое ЦРС?",
        "history": initial_history,
        "user": user,
    }, "4") == _answer_cache_key({
        "question": "Что такое ЦРС? ",
        "history": repeated_question_history,
        "user": user,
    }, "4")
    assert _answer_cache_key({
        "question": "Что такое ЦРС?",
        "history": initial_history,
        "user": user,
    }, "4") != _answer_cache_key({
        "question": "Что такое ЦРС?",
        "history": initial_history,
        "user": user,
    }, "5")


def test_cache_key_stays_stable_across_multiple_identical_question_turns():
    user = SimpleNamespace(id=uuid4(), role=Role.student)
    context = [
        {"role": "user", "content": "Предыдущий вопрос"},
        {"role": "assistant", "content": "Предыдущий ответ."},
    ]
    repeated_turn = [
        {"role": "user", "content": "Что такое ЦРС?"},
        {"role": "assistant", "content": "Ответ [1]."},
    ]
    first_key = _answer_cache_key({
        "question": "Что такое ЦРС?",
        "history": [*context, *repeated_turn],
        "user": user,
    }, "4")
    later_key = _answer_cache_key({
        "question": "Что такое ЦРС?",
        "history": [*context, *repeated_turn, *repeated_turn],
        "user": user,
    }, "4")

    assert first_key == later_key


def test_document_cache_invalidation_bumps_revision_and_deletes_entries():
    class RedisStub:
        incr = AsyncMock(return_value=6)
        delete = AsyncMock(return_value=2)

        async def scan_iter(self, **kwargs):
            assert kwargs == {"match": "assistant:answer:*", "count": 500}
            for key in ("assistant:answer:v5:first", "assistant:answer:v5:second"):
                yield key

    redis_client = RedisStub()

    revision = asyncio.run(invalidate_answer_cache(redis_client, "test"))

    assert revision == "6"
    redis_client.incr.assert_awaited_once()
    redis_client.delete.assert_awaited_once_with(
        "assistant:answer:v5:first",
        "assistant:answer:v5:second",
    )


def test_knowledge_returns_cached_answer_with_current_sources():
    user_id = uuid4()
    chunk_id = uuid4()
    document_id = uuid4()
    redis_client = SimpleNamespace(
        get=AsyncMock(return_value=json.dumps({
            "answer": "Условие указано в документе [1].",
            "sources": [{
                "id": str(chunk_id),
                "document_id": str(document_id),
                "title": "Правила",
                "source": "rules.pdf",
                "page": 2,
                "excerpt": "Условие указано в документе.",
            }],
        })),
        set=AsyncMock(),
    )
    user = SimpleNamespace(id=user_id, role=Role.student)
    state = {
        "question": "Какое условие?",
        "user": user,
        "db": SimpleNamespace(),
        "redis": redis_client,
    }

    with patch("app.ai.graph.get_document_cache_revision", new=AsyncMock(return_value="1")), \
            patch("app.ai.graph.retrieve", new=AsyncMock()) as retrieve, \
            patch("app.ai.graph._cached_sources_accessible", new=AsyncMock(return_value=True)):
        result = asyncio.run(knowledge(state))

    assert result["answer"] == "Условие указано в документе [1]."
    assert result["sources"] == [{
        "id": str(chunk_id),
        "document_id": str(document_id),
        "title": "Правила",
        "source": "rules.pdf",
        "page": 2,
        "excerpt": "Условие указано в документе.",
    }]
    redis_client.get.assert_awaited_once()
    retrieve.assert_not_awaited()
    redis_client.set.assert_not_awaited()


def test_retrieve_uses_async_profile_query_without_lazy_relationship_access():
    class UserWithoutProfileLoad:
        id = uuid4()
        role = Role.student

        @property
        def profile(self):
            raise AssertionError("retrieve must not lazy-load the user profile")

    class EmbeddingModel:
        def encode(self, *args, **kwargs):
            return SimpleNamespace(tolist=lambda: [0.1])

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=None),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])),
    )
    qdrant = SimpleNamespace(
        collection_exists=lambda _: True,
        query_points=lambda **_: SimpleNamespace(points=[]),
    )
    with patch.object(rag, "_models", return_value=(EmbeddingModel(), object())), \
            patch.object(rag, "_qdrant", return_value=qdrant):
        assert asyncio.run(rag.retrieve(db, UserWithoutProfileLoad(), "test")) == []
    db.scalar.assert_awaited_once()


def test_chunk_text_respects_limit_and_keeps_all_content():
    text = "Первый абзац с данными.\n\n" + ("второй текст " * 50)
    chunks = chunk_text(text, max_chars=100, overlap=10)
    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert "Первый абзац" in chunks[0]
    assert any("второй текст" in chunk for chunk in chunks[1:])


def test_rrf_combines_rankings_without_duplicate_hits():
    ranked = reciprocal_rank_fusion(
        [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
        [{"id": "b", "text": "B"}, {"id": "c", "text": "C"}],
    )
    assert [item["id"] for item in ranked] == ["b", "a", "c"]
    assert len({item["id"] for item in ranked}) == 3


def test_document_group_and_role_filters_are_both_enforced():
    assert document_accessible("student", ["student"], ["group-1"], "group-1")
    assert not document_accessible("student", ["admin"], [], "group-1")
    assert not document_accessible("student", ["student"], ["group-2"], "group-1")


def test_citation_guard_rejects_missing_or_unknown_sources():
    assert citations_are_valid("Правило [1].", 1)
    assert citations_are_valid("Правило 【1】.", 1)
    assert citation_indices("Правило 【1】.") == {1}
    assert not citations_are_valid("Ответ без ссылки.", 1)
    assert not citations_are_valid("Правило [2].", 1)
    assert citation_diagnostics("Ответ без ссылки.", 1) == {
        "status": "missing_citations",
        "citation_indices": [],
        "invalid_citation_indices": [],
        "available_source_count": 1,
    }
    assert citation_diagnostics("Правило [2].", 1) == {
        "status": "unknown_source_indices",
        "citation_indices": [2],
        "invalid_citation_indices": [2],
        "available_source_count": 1,
    }


def test_retrieval_metrics_calculate_recall_and_mrr():
    assert recall_at_k({"doc-a"}, ["doc-b", "doc-a"], 2) == 1
    assert reciprocal_rank({"doc-a"}, ["doc-b", "doc-a"]) == 0.5


def test_hit_at_k_rewards_only_top_k_hits():
    ranked = ["doc-b", "doc-c", "doc-a"]
    assert hit_at_k({"doc-a"}, ranked, 1) == 0
    assert hit_at_k({"doc-a"}, ranked, 3) == 1
    assert hit_at_k({"doc-a", "doc-b"}, ranked, 1) == 1
    assert hit_at_k(set(), ranked, 5) == 0
    assert reciprocal_rank({"doc-a"}, ranked) == pytest.approx(1 / 3)


def test_pii_masking_covers_email_and_phone():
    masked = redact_personal_data("Свяжитесь: student@example.test, +7 999 123-45-67")
    assert "student@example.test" not in masked
    assert "999 123-45-67" not in masked
