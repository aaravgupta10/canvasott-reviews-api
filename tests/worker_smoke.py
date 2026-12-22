"""Run against a dedicated, disposable Redis instance, outside the pytest suite."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from alembic import command
from alembic.config import Config
from celery.contrib.testing.worker import start_worker
from fastapi.testclient import TestClient
from sqlalchemy import select


def smoke_test():
    from app.db import SessionLocal, engine
    from app.main import app
    from app.models import AccessLog
    from app.tasks import celery_app

    celery_app.conf.task_default_queue = f"smoke-{uuid4().hex}"
    command.upgrade(Config("alembic.ini"), "head")

    def messages():
        with SessionLocal() as db:
            return db.scalars(select(AccessLog.text).order_by(AccessLog.id)).all()

    with TestClient(app) as client:
        assert client.get("/reviews/trends").json() == []
        assert client.get("/reviews/?category_id=7").json() == {
            "items": [],
            "next_cursor": None,
        }
    assert messages() == []  # Both requests finished before the worker even started.
    with start_worker(celery_app, pool="solo", perform_ping_check=False):
        deadline = monotonic() + 10
        while len(messages()) < 2 and monotonic() < deadline:
            sleep(0.1)
        assert messages() == ["GET /reviews/trends", "GET /reviews/?category_id=7"], messages()
    engine.dispose()
    print("Both requests returned before the worker wrote the expected access logs.")


if __name__ == "__main__":
    if "TEST_REDIS_URL" not in os.environ:
        raise SystemExit("Set TEST_REDIS_URL to a disposable Redis URL.")
    with TemporaryDirectory() as folder:
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(folder) / 'worker.db'}"
        os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]
        smoke_test()
