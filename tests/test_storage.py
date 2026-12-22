import pytest
from kombu.exceptions import OperationalError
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


def test_broker_failure_is_reported_without_inline_write(client, db, monkeypatch):
    def unavailable(message):
        raise OperationalError("queue failed")

    monkeypatch.setattr(log_access, "delay", unavailable)
    assert client.get("/reviews/trends").status_code == 503
    assert db.scalar(select(AccessLog)) is None
