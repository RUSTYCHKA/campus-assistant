import asyncio
import math
import re
from dataclasses import dataclass
from time import perf_counter
from uuid import UUID

from qdrant_client import QdrantClient, models
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Document, DocumentChunk, DocumentStatus, StudentProfile, User

_embedding_model = None
_reranker = None

# Таймаут HTTP-запросов к Qdrant: дефолтных 5 секунд не хватает для больших upsert.
QDRANT_TIMEOUT_SECONDS = 120.0
# Размер батча при загрузке точек в Qdrant.
QDRANT_UPSERT_BATCH_SIZE = 64


class NoExtractableTextError(ValueError):
    """В документе не найден текст (например, сканированный PDF без OCR)."""


def _models():
    global _embedding_model, _reranker
    if _embedding_model is None or _reranker is None:
        try:
            from sentence_transformers import CrossEncoder, SentenceTransformer
        except ImportError as exc:
            raise RuntimeError("Установите AI-зависимости из requirements-ai.txt для BGE-M3 и reranker") from exc
        if _embedding_model is None:
            _embedding_model = SentenceTransformer(settings.embedding_model)
        if _reranker is None:
            _reranker = CrossEncoder(settings.reranker_model)
    return _embedding_model, _reranker


def _qdrant() -> QdrantClient:
    return QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=QDRANT_TIMEOUT_SECONDS,
    )


def chunk_text(text: str, max_chars: int | None = None, overlap: int | None = None) -> list[str]:
    max_chars = max_chars or settings.rag_chunk_size
    overlap = overlap if overlap is not None else settings.rag_chunk_overlap
    if max_chars < 1 or overlap < 0 or overlap >= max_chars:
        raise ValueError("Некорректные параметры разбиения документа")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        while len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            cut = paragraph.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            chunks.append(paragraph[:cut].strip())
            paragraph = paragraph[max(0, cut - overlap):].strip()
        if current and len(current) + len(paragraph) + 2 > max_chars:
            chunks.append(current)
            current = current[-overlap:] + "\n\n" + paragraph if overlap else paragraph
        else:
            current = f"{current}\n\n{paragraph}".strip()
    if current:
        chunks.append(current)
    return chunks


def chunk_pages(
    pages: list[tuple[int | None, str]],
    max_chars: int | None = None,
    overlap: int | None = None,
) -> list[tuple[str, int | None]]:
    """Разбивает текст постранично, сохраняя номер страницы у каждого фрагмента."""
    result: list[tuple[str, int | None]] = []
    for page, text in pages:
        if not text or not text.strip():
            continue
        for chunk in chunk_text(text, max_chars=max_chars, overlap=overlap):
            result.append((chunk, page))
    return result


def reciprocal_rank_fusion(*rankings: list[dict], k: int = 60) -> list[dict]:
    scores: dict[str, float] = {}
    items: dict[str, dict] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            key = str(item["id"])
            scores[key] = scores.get(key, 0) + 1 / (k + rank)
            items[key] = item
    return sorted(
        ({**items[key], "rrf_score": score} for key, score in scores.items()),
        key=lambda item: item["rrf_score"],
        reverse=True,
    )


def document_accessible(role: str, allowed_roles: list[str], allowed_groups: list[str], group_id: str | None) -> bool:
    return role in allowed_roles and (not allowed_groups or (group_id is not None and group_id in allowed_groups))



def citations_are_valid(answer: str, source_count: int) -> bool:
    citations = citation_indices(answer)
    return bool(citations) and citations.issubset(set(range(1, source_count + 1)))



def citation_indices(answer: str) -> set[int]:
    pattern = re.compile(r"\[([0-9]+)\]|【([0-9]+)】")
    return {int(match.group(1) or match.group(2)) for match in pattern.finditer(answer)}


def normalize_citations(answer: str) -> str:
    return re.sub(r"【([0-9]+)】", r"[\1]", answer)



async def index_document(
    db: AsyncSession, document: Document, text: str | list[tuple[int | None, str]]
) -> int:
    pages = [(None, text)] if isinstance(text, str) else text
    chunks = chunk_pages(pages)
    if not chunks:
        raise NoExtractableTextError("В документе не найден текст; возможно, требуется OCR")
    embedding_model, _ = _models()
    vectors = embedding_model.encode([chunk for chunk, _ in chunks], normalize_embeddings=True).tolist()
    client = _qdrant()
    if not client.collection_exists(settings.qdrant_collection):
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
        )
    records = [
        DocumentChunk(
            document_id=document.id,
            chunk_index=index,
            content=chunk,
            page=page,
            source=document.filename,
        )
        for index, (chunk, page) in enumerate(chunks)
    ]
    db.add_all(records)
    await db.flush()
    points = [
        models.PointStruct(
            id=str(record.id),
            vector=vector,
            payload={
                "chunk_id": str(record.id),
                "document_id": str(document.id),
                "title": document.title,
                "source": document.filename,
                "page": record.page,
                "category": document.category,
                "allowed_roles": document.allowed_roles,
                "allowed_groups": [str(group_id) for group_id in document.allowed_groups],
                "text": record.content,
            },
        )
        for record, vector in zip(records, vectors, strict=True)
    ]
    for start in range(0, len(points), QDRANT_UPSERT_BATCH_SIZE):
        client.upsert(
            collection_name=settings.qdrant_collection,
            points=points[start : start + QDRANT_UPSERT_BATCH_SIZE],
        )
    return len(records)


@dataclass
class RetrievedSource:
    chunk_id: UUID
    document_id: UUID
    title: str
    source: str
    page: int | None
    text: str
    score: float


class _Stopwatch:
    def __init__(self, sink: dict[str, float]) -> None:
        self.sink = sink
        self.mark = perf_counter()

    def lap(self, name: str) -> None:
        now = perf_counter()
        self.sink[name] = round((now - self.mark) * 1000, 2)
        self.mark = now


async def retrieve(
    db: AsyncSession, user: User, question: str, metrics: dict | None = None
) -> list[RetrievedSource]:
    timings: dict[str, float] = {}
    try:
        return await _retrieve(db, user, question, timings)
    finally:
        if metrics is not None:
            metrics["retrieval_stages_ms"] = timings
            metrics["retrieval_ms"] = round(sum(timings.values()), 2)


async def _retrieve(db: AsyncSession, user: User, question: str, timings: dict[str, float]) -> list[RetrievedSource]:
    watch = _Stopwatch(timings)
    embedding_model, reranker = _models()
    watch.lap("load_models")
    qdrant = _qdrant()
    # Блокирующие вызовы выносятся в поток, чтобы не останавливать event loop для других пользователей.
    if not await asyncio.to_thread(qdrant.collection_exists, settings.qdrant_collection):
        return []
    vector = (await asyncio.to_thread(
        embedding_model.encode, question, normalize_embeddings=True
    )).tolist()
    watch.lap("embed_query")
    dense = (await asyncio.to_thread(
        qdrant.query_points,
        collection_name=settings.qdrant_collection,
        query=vector,
        limit=settings.rag_candidate_limit,
        with_payload=True,
    )).points
    watch.lap("qdrant_dense")
    profile_group_id = await db.scalar(
        select(StudentProfile.group_id).where(StudentProfile.user_id == user.id)
    )
    group_id = str(profile_group_id) if profile_group_id else None
    allowed_docs = await db.scalars(
        select(Document).where(
            Document.status == DocumentStatus.indexed,
            Document.allowed_roles.contains([user.role.value]),
        )
    )
    allowed_documents = [
        document for document in allowed_docs.all()
        if document_accessible(user.role.value, document.allowed_roles, document.allowed_groups, group_id)
    ]
    allowed = {str(document.id) for document in allowed_documents}
    watch.lap("access_filter")
    if not allowed:
        return []
    dense_rank = [
        {"id": hit.payload["chunk_id"], "score": float(hit.score), **hit.payload}
        for hit in dense
        if hit.payload and hit.payload.get("document_id") in allowed
        and document_accessible(user.role.value, hit.payload.get("allowed_roles", []),
                                hit.payload.get("allowed_groups", []), group_id)
    ]
    terms = [term for term in re.findall(r"\w+", question.lower()) if len(term) > 2]
    lexical = []
    if terms:
        lexical_rows = await db.execute(
            select(DocumentChunk, Document).join(Document).where(
                Document.id.in_([UUID(value) for value in allowed]),
                or_(*(DocumentChunk.content.ilike(f"%{term}%") for term in terms[:8])),
            ).limit(500)
        )
        for chunk, document in lexical_rows.all():
            if not document_accessible(user.role.value, document.allowed_roles, document.allowed_groups, group_id):
                continue
            score = sum(chunk.content.lower().count(term) for term in terms)
            if score:
                lexical.append({
                    "id": str(chunk.id), "score": score, "chunk_id": str(chunk.id),
                    "document_id": str(chunk.document_id), "title": document.title,
                    "source": chunk.source, "page": chunk.page, "text": chunk.content,
                })
    lexical.sort(key=lambda item: item["score"], reverse=True)
    fused = reciprocal_rank_fusion(dense_rank, lexical[:settings.rag_candidate_limit])[:settings.rag_candidate_limit]
    watch.lap("lexical_and_fusion")
    if not fused:
        return []
    scores = await asyncio.to_thread(
        reranker.predict, [(question, item["text"]) for item in fused]
    )
    watch.lap("rerank")
    ranked = sorted(zip(fused, scores, strict=True), key=lambda pair: float(pair[1]), reverse=True)
    output = []
    for item, score in ranked[:settings.rag_result_limit]:
        raw_score = float(score)
        calibrated = 1 / (1 + math.exp(-max(min(raw_score, 50), -50)))
        if calibrated < settings.rag_min_score:
            continue
        raw_page = item.get("page")
        output.append(RetrievedSource(
            chunk_id=UUID(item["chunk_id"]),
            document_id=UUID(item["document_id"]),
            title=item.get("title", "Документ"),
            source=item.get("source", ""),
            page=int(raw_page) if raw_page is not None else None,
            text=item["text"],
            score=calibrated,
        ))
    return output
