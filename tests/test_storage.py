import pytest
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import AccessLog, Category, ReviewHistory
from app.tasks import log_access


@pytest.mark.parametrize(("stars", "category_id"), [(0, 1), (11, 1), (4.5, 1), (4, 2)])
def test_invalid_history_is_rejected(db, stars, category_id):
    db.add(Category(id=1, name="Comedy", description="Short films"))
    db.flush()
    db.add(ReviewHistory(stars=stars, review_id="review", category_id=category_id))
    with pytest.raises(IntegrityError):
        db.commit()


def test_category_name_must_be_unique(db):
    db.add_all(Category(name="Comedy", description="Short films") for _ in range(2))
    with pytest.raises(IntegrityError):
        db.commit()


def test_task_persists_exact_message(db):
    log_access.run("GET /reviews/trends")
    assert db.scalars(select(AccessLog.text)).all() == ["GET /reviews/trends"]


@pytest.mark.parametrize("path", ["/reviews/trends", "/reviews/?category_id=1"])
@pytest.mark.parametrize("error", [OperationalError, RedisError])
def test_broker_failure_is_reported_without_inline_write(client, db, monkeypatch, path, error):
    def unavailable(message):
        raise error("queue failed")

    monkeypatch.setattr(log_access, "delay", unavailable)
    response = client.get(path)
    assert response.status_code == 503
    assert response.json()["detail"] == "Access log queue unavailable"
    assert db.scalar(select(AccessLog)) is None


def test_worker_can_commit_during_an_open_read(db):
    connection = db.connection()
    assert connection.exec_driver_sql("PRAGMA journal_mode").scalar_one() == "wal"
    connection.exec_driver_sql("BEGIN")
    assert db.scalar(select(AccessLog)) is None
    log_access.run("GET /reviews/trends")
    # The existing transaction still sees its old snapshot.
    assert db.scalar(select(AccessLog)) is None
    db.rollback()
    assert db.scalar(select(AccessLog.text)) == "GET /reviews/trends"
