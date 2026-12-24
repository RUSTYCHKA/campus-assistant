from app.workers.celery_app import celery


def test_document_index_task_is_registered_on_worker_startup():
    celery.loader.import_default_modules()
    assert "documents.index" in celery.tasks
