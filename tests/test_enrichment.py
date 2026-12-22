import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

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
    return provider_response(json.dumps({"labels": labels}))


def provider_response(content):
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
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


@pytest.mark.parametrize(
    "failure",
    [
        "missing-key",
        "blank-key",
        "timeout",
        "duplicate",
        "malformed-json",
        "null-content",
        "invalid-labels",
        "invalid-index",
        "oversized-tone",
        "invalid-sentiment",
        "blank-tone",
    ],
)
def test_model_failure_leaves_database_unchanged(db, client, monkeypatch, failure):
    seed(db, 2)

    def respond(*args, **kwargs):
        if failure == "timeout":
            raise httpx.ReadTimeout("private provider details")
        if failure == "malformed-json":
            return provider_response('{"labels": private')
        if failure == "null-content":
            return provider_response(None)
        label = {"index": 0, "tone": "happy", "sentiment": "positive"}
        invalid_labels = {
            "duplicate": [label, label],
            "invalid-labels": {"0": label},
            "invalid-index": [label, {**label, "index": "1"}],
            "oversized-tone": [label, {**label, "index": 1, "tone": "x" * 256}],
            "invalid-sentiment": [label, {**label, "index": 1, "sentiment": "happy"}],
            "blank-tone": [label, {**label, "index": 1, "tone": "  "}],
        }
        assert failure in invalid_labels, "The provider should not be called without an API key"
        return completion(invalid_labels[failure])

    api_keys = {"missing-key": "", "blank-key": " \t "}
    monkeypatch.setattr(settings, "openai_api_key", api_keys.get(failure, "test-only"))
    monkeypatch.setattr(httpx, "post", respond)
    result = client.get("/reviews/?category_id=1")
    assert result.status_code == 503
    assert "private" not in result.text
    assert db.execute(select(ReviewHistory.tone, ReviewHistory.sentiment)).all() == [
        (None, None),
        (None, None),
    ]


def test_concurrent_classification_returns_stored_labels(db, client, monkeypatch):
    seed(db)
    barrier = Barrier(2, timeout=10)
    proposed_labels = [("happy", "positive"), ("annoyed", "negative")]
    responses = iter(proposed_labels)

    def respond(*args, **kwargs):
        tone, sentiment = next(responses)
        barrier.wait()
        return completion([{"index": 0, "tone": tone, "sentiment": sentiment}])

    def request_labels():
        response = client.get("/reviews/?category_id=1")
        assert response.status_code == 200
        item = response.json()["items"][0]
        return item["tone"], item["sentiment"]

    monkeypatch.setattr(settings, "openai_api_key", "test-only")
    monkeypatch.setattr(httpx, "post", respond)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(request_labels)
        second = executor.submit(request_labels)
        stored = first.result()
        assert second.result() == stored

    assert stored in proposed_labels
    assert db.execute(select(ReviewHistory.tone, ReviewHistory.sentiment)).one() == stored
