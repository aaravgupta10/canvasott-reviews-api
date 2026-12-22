from celery import Celery
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import SessionLocal
from app.models import AccessLog

celery_app = Celery("reviews", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
    task_publish_retry=False,
)


@celery_app.task(
    ignore_result=True, autoretry_for=(OperationalError,), retry_backoff=True, max_retries=3
)
def log_access(text: str) -> None:
    with SessionLocal.begin() as session:
        session.add(AccessLog(text=text))
