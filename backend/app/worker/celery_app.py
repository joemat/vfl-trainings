from celery import Celery

from app.config import get_settings
from app.logging_utils import configure_logging
from app.services.jobs import TASK_SOFT_TIME_LIMIT_S, TASK_TIME_LIMIT_S

configure_logging()
celery_app = Celery("laufzeiten", broker=get_settings().redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=TASK_SOFT_TIME_LIMIT_S,
    task_time_limit=TASK_TIME_LIMIT_S,
    broker_connection_retry_on_startup=True,
    task_serializer="json",
    accept_content=["json"],
)
