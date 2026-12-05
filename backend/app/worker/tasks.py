import uuid

from app.config import get_settings
from app.db.session import get_session_factory
from app.providers.registry import get_provider
from app.security.crypto import TokenCipher
from app.services.jobs import run_job
from app.worker.celery_app import celery_app


@celery_app.task(name="jobs.process")
def process_job(job_id: str) -> None:
    settings = get_settings()
    run_job(
        get_session_factory(),
        uuid.UUID(job_id),
        provider=get_provider(),
        cipher=TokenCipher(settings.token_encryption_keys),
        settings=settings,
    )
