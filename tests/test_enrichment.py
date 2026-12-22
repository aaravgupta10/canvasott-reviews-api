import json

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Category, ReviewHistory


def seed(db, count=1):
    db.add(Category(id=1, name="Comedy", description="Short films"))
    db.flush()
    for i in range(1, count + 1):
        db.add(ReviewHistory(id=i, review_id=str(i), stars=9, category_id=1, text=f"Funny {i}"))
    db.commit()


def completion(labels):
    message = {"content": json.dumps({"labels": labels})}
    return httpx.Response(
        200,
        json={"choices": [{"message": message}]},
        request=httpx.Request("POST", "https://example.test"),
    )


def test_classify_only_missing_visible_versions_once(db, client, monkeypatch):
    seed(db, 16)
    db.get(ReviewHistory, 16).text = None
    db.get(ReviewHistory, 15).tone = "prior"
    for i in range(2, 14):
        row = db.get(ReviewHistory, i)
        row.tone, row.sentiment = "upbeat", "positive"
    db.commit()
    calls = []

    def respond(url, **kwargs):
        messages = kwargs["json"]["messages"]
        calls.append(json.loads(messages[1]["content"]))
        return completion(
            [
                {"index": 1, "tone": "amused", "sentiment": "positive"},
                {"index": 0, "tone": "pleased", "sentiment": "positive"},
            ]
        )

    monkeypatch.setattr(settings, "openai_api_key", "test-only")
    monkeypatch.setattr(httpx, "post", respond)
    for _ in range(2):
        page = client.get("/reviews/?category_id=1").json()["items"]
        assert [item["tone"] for item in page[:3]] == ["pleased", "prior", "amused"]
        assert page[0]["sentiment"] == "positive"
        assert page[1]["sentiment"] is None
    assert calls == [
        [{"index": 0, "text": None, "stars": 9}, {"index": 1, "text": "Funny 14", "stars": 9}]
    ]
    assert db.get(ReviewHistory, 1).tone is None


@pytest.mark.parametrize("failure", ["missing-key", "timeout", "duplicate"])
def test_model_failure_leaves_database_unchanged(db, client, monkeypatch, failure):
    seed(db, 2)

    def respond(*args, **kwargs):
        if failure == "timeout":
            raise httpx.ReadTimeout("private provider details")
        assert failure == "duplicate"
        return completion([{"index": 0, "tone": "happy", "sentiment": "positive"}] * 2)

    if failure != "missing-key":
        monkeypatch.setattr(settings, "openai_api_key", "test-only")
    monkeypatch.setattr(httpx, "post", respond)
    result = client.get("/reviews/?category_id=1")
    assert result.status_code == 503
    assert "private" not in result.text
    assert db.scalars(select(ReviewHistory.tone)).all() == [None, None]
