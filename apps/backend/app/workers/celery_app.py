from celery import Celery

from app.core.config import settings

celery = Celery(
    "campus",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)
celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    timezone="Europe/Moscow",
    enable_utc=True,
)
