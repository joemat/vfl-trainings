from celery import Celery

from app.config import get_settings
from app.logging_utils import configure_logging

configure_logging()
celery_app = Celery("laufzeiten", broker=get_settings().redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=30 * 60,
    broker_connection_retry_on_startup=True,
    task_serializer="json",
    accept_content=["json"],
)
