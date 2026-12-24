import asyncio
import logging
from pathlib import Path
import traceback

from bs4 import BeautifulSoup
from celery.utils.log import get_task_logger
from pypdf import PdfReader
from sqlalchemy import delete, select
from docx import Document as WordDocument
from redis.exceptions import RedisError

from app.core.db import SessionLocal, engine
from app.core.config import settings
from app.ai.cache import invalidate_answer_cache
from app.ai.rag import NoExtractableTextError, index_document
from app.models import Document, DocumentChunk, DocumentStatus, DocumentVersion
from app.workers.celery_app import celery

logger = get_task_logger(__name__)


def extract_pages(path: Path) -> list[tuple[int | None, str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages: list[tuple[int | None, str]] = []
        for index, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append((index, text))
        return pages
    if suffix == ".docx":
        document = WordDocument(str(path))
        text = "\n\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())
        return [(None, text)] if text.strip() else []
    content = path.read_text(encoding="utf-8", errors="replace")
    if suffix in {".html", ".htm"}:
        content = BeautifulSoup(content, "html.parser").get_text("\n", strip=True)
    return [(None, content)] if content.strip() else []


def extract_text(path: Path) -> str:
    return "\n\n".join(text for _, text in extract_pages(path))


@celery.task(name="documents.index", bind=True, max_retries=2, default_retry_delay=30)
def index_document_task(self, document_id: str):
    try:
        asyncio.run(_run_index_document(document_id))
    except NoExtractableTextError as exc:
        # Повторный запуск не поможет: в документе нет текстового слоя (нужен OCR).
        logger.warning(
            "Document indexing skipped: %s", exc, extra={"document_id": document_id}
        )
    except Exception as exc:
        logger.exception("Document indexing failed", extra={"document_id": document_id})
        raise self.retry(exc=exc)


async def _run_index_document(document_id: str):
    try:
        await _index_document(document_id)
    finally:
        # Закрываем соединения пула до закрытия event loop, созданного asyncio.run,
        # иначе следующий запуск задачи получит соединения, привязанные к мёртвому циклу.
        try:
            await engine.dispose()
        except Exception:
            logger.exception(
                "Could not dispose database engine after indexing",
                extra={"document_id": document_id},
            )


async def _index_document(document_id: str):
    async with SessionLocal() as db:
        document = await db.get(Document, document_id)
        if document is None:
            raise ValueError("Document does not exist")
        document.status, document.error = DocumentStatus.processing, None
        document.add_processing_log("Worker получил задачу и начал обработку.")
        version = await db.scalar(
            select(DocumentVersion).where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.version.desc()).limit(1)
        )
        if version:
            version.status = DocumentStatus.processing
        await db.commit()
        try:
            document.add_processing_log("Извлекаю текст из файла.")
            await db.commit()
            pages = extract_pages(Path(document.file_path))
            text_length = sum(len(text) for _, text in pages)
            if not text_length:
                raise NoExtractableTextError(
                    "В документе не извлечён текст; сканированным PDF требуется подключенный OCR"
                )
            if any(page is not None for page, _ in pages):
                document.add_processing_log(
                    f"Текст извлечён: {text_length} символов, страниц с текстом: {len(pages)}."
                )
            else:
                document.add_processing_log(f"Текст извлечён: {text_length} символов.")
            document.add_processing_log(
                "Загружаю модели эмбеддингов и reranker, затем строю индекс. Первая загрузка может занять время."
            )
            await db.commit()
            old_chunk_ids = (await db.scalars(
                select(DocumentChunk.id).where(DocumentChunk.document_id == document.id)
            )).all()
            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            await index_document(db, document, pages)
            document.add_processing_log("Фрагменты и векторы сохранены в Qdrant.")
            if old_chunk_ids:
                from qdrant_client import QdrantClient, models

                qdrant = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
                qdrant.delete(
                    collection_name=settings.qdrant_collection,
                    points_selector=models.PointIdsList(points=[str(chunk_id) for chunk_id in old_chunk_ids]),
                )
            document.status, document.error = DocumentStatus.indexed, None
            document.add_processing_log("Индексация завершена.")
            if version:
                version.status = DocumentStatus.indexed
            await db.commit()
            import redis.asyncio as redis

            try:
                redis_client = redis.from_url(settings.redis_url, decode_responses=True)
                try:
                    await invalidate_answer_cache(redis_client, "document_indexed")
                except RedisError:
                    logger.exception(
                        "Could not invalidate answer cache after document indexing",
                        extra={"document_id": document_id},
                    )
                finally:
                    await redis_client.aclose()
            except RedisError:
                logger.exception(
                    "Could not connect to Redis after document indexing",
                    extra={"document_id": document_id},
                )
        except Exception as exc:
            error_trace = traceback.format_exc()
            await db.rollback()
            document = await db.get(Document, document_id)
            if document:
                document.status, document.error = DocumentStatus.failed, str(exc)[:2000]
                document.add_processing_log(f"Ошибка индексации: {type(exc).__name__}: {exc}", level="error")
                document.add_processing_log(error_trace[-8000:], level="error")
                version = await db.scalar(
                    select(DocumentVersion).where(DocumentVersion.document_id == document.id)
                    .order_by(DocumentVersion.version.desc()).limit(1)
                )
                if version:
                    version.status = DocumentStatus.failed
                await db.commit()
            raise
