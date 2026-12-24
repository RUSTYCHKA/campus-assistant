import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

DOCUMENT_CACHE_REVISION_KEY = "assistant:documents:revision"
ANSWER_CACHE_PATTERN = "assistant:answer:*"


async def get_document_cache_revision(redis_client: Redis) -> str:
    revision = await redis_client.get(DOCUMENT_CACHE_REVISION_KEY)
    return str(revision) if revision is not None else "0"


async def invalidate_answer_cache(redis_client: Redis, reason: str) -> str:
    try:
        revision = str(await redis_client.incr(DOCUMENT_CACHE_REVISION_KEY))
    except RedisError:
        logger.exception("Could not bump assistant document-cache revision", extra={"reason": reason})
        raise

    deleted = 0
    batch: list[str] = []
    try:
        async for key in redis_client.scan_iter(match=ANSWER_CACHE_PATTERN, count=500):
            batch.append(key)
            if len(batch) == 500:
                deleted += await redis_client.delete(*batch)
                batch.clear()
        if batch:
            deleted += await redis_client.delete(*batch)
    except RedisError:
        logger.warning(
            "Old assistant answer-cache entries could not all be removed",
            extra={"reason": reason, "revision": revision, "deleted": deleted},
            exc_info=True,
        )

    logger.info(
        "Assistant answer cache invalidated",
        extra={"reason": reason, "revision": revision, "deleted": deleted},
    )
    return revision
