import base64
from datetime import datetime, timedelta

import pytest

from app.models import Category, ReviewHistory

CREATED_AT = datetime(2025, 1, 2, 12)


def add_categories(db, count):
    db.add_all(
        Category(id=i, name=f"Category {i}", description=f"Description {i}")
        for i in range(1, count + 1)
    )
    db.commit()


def add_review(db, version_id, category_id, stars=4, *, review_id=None, created_at=CREATED_AT):
    db.add(
        ReviewHistory(
            id=version_id,
            text=f"Review version {version_id}",
            stars=stars,
            review_id=review_id or f"review-{version_id}",
            created_at=created_at,
            updated_at=created_at,
            tone="neutral",
            sentiment="neutral",
            category_id=category_id,
        )
    )


def test_trends_ranks_five_nonempty_categories_using_latest_versions(client, db, logs):
    add_categories(db, 7)
    add_review(db, 1, 1, 1, review_id="edited")
    add_review(db, 2, 1, 5, review_id="edited")
    add_review(db, 3, 1, 4)
    add_review(db, 4, 2, 5)
    add_review(db, 5, 3, 4)
    add_review(db, 6, 4, 3)
    add_review(db, 7, 5, 2)
    add_review(db, 8, 6, 2)
    add_review(db, 9, 2, 4, review_id="moved")
    add_review(db, 10, 6, 5, review_id="moved", created_at=CREATED_AT - timedelta(days=1))
    db.commit()

    response = client.get("/reviews/trends")

    expected_ranking = [(1, 4.5, 2), (2, 4.5, 2), (3, 4, 1), (4, 3, 1), (5, 2, 1)]
    assert response.status_code == 200
    assert response.json() == [
        {
            "id": category_id,
            "name": f"Category {category_id}",
            "description": f"Description {category_id}",
            "average_stars": average,
            "total_reviews": count,
        }
        for category_id, average, count in expected_ranking
    ]
    assert logs == ["GET /reviews/trends"]


def test_reviews_pages_through_tied_timestamps_and_excludes_superseded_rows(client, db, logs):
    add_categories(db, 2)
    for version_id in range(1, 18):
        add_review(db, version_id, 1)
    add_review(db, 100, 1, created_at=CREATED_AT - timedelta(days=1))
    add_review(db, 101, 1, review_id="review-17", created_at=CREATED_AT - timedelta(days=1))
    add_review(db, 102, 1, review_id="moved")
    add_review(db, 103, 2, review_id="moved")
    db.commit()

    first = client.get("/reviews/", params={"category_id": 1})

    assert first.status_code == 200
    page = first.json()
    assert set(page) == {"items", "next_cursor"}
    assert [item["id"] for item in page["items"]] == list(range(17, 2, -1))
    assert page["items"][0] == {
        "id": 17,
        "text": "Review version 17",
        "stars": 4,
        "review_id": "review-17",
        "created_at": CREATED_AT.isoformat(),
        "tone": "neutral",
        "sentiment": "neutral",
        "category_id": 1,
    }
    cursor = page["next_cursor"]
    assert isinstance(cursor, str) and cursor

    second = client.get("/reviews/", params={"category_id": 1, "cursor": cursor})

    assert second.status_code == 200
    assert [item["id"] for item in second.json()["items"]] == [2, 1, 100]
    assert second.json()["next_cursor"] is None
    assert logs == ["GET /reviews/?category_id=1"] * 2
    other_category = client.get("/reviews/", params={"category_id": 2, "cursor": cursor})
    assert other_category.status_code == 400


def test_empty_reviews_and_trends(client, db):
    add_categories(db, 1)

    trends = client.get("/reviews/trends")
    reviews = client.get("/reviews/", params={"category_id": 1})

    assert trends.status_code == reviews.status_code == 200
    assert trends.json() == []
    assert reviews.json() == {"items": [], "next_cursor": None}


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"category_id": 0},
        {"category_id": -1},
        {"category_id": 2**63},
        {"category_id": "xyz"},
    ],
)
def test_invalid_category_id(client, params):
    assert client.get("/reviews/", params=params).status_code == 422


@pytest.mark.parametrize(
    "cursor",
    [
        "!invalid!",
        "",
        "a" * 129,
        "é",
        *[
            base64.urlsafe_b64encode(raw.encode()).decode()
            for raw in ("1:01", "1:999", f"1:{2**63}", f"1:{-(2**63) - 1}")
        ],
    ],
)
def test_invalid_cursor_is_rejected_before_logging(client, db, cursor, logs):
    add_categories(db, 1)
    add_review(db, 1, 1)
    db.commit()

    response = client.get("/reviews/", params={"category_id": 1, "cursor": cursor})

    assert response.status_code == 400
    assert logs == []


def test_cursor_survives_a_review_moving_to_another_category(client, db):
    add_categories(db, 2)
    for i in range(1, 18):
        add_review(db, i, 1)
    db.commit()
    page = client.get("/reviews/?category_id=1").json()
    anchor = page["items"][-1]
    add_review(db, 18, 2, review_id=anchor["review_id"])
    db.commit()
    result = client.get("/reviews/", params={"category_id": 1, "cursor": page["next_cursor"]})
    assert [row["id"] for row in result.json()["items"]] == [2, 1]


def test_server_timestamp_and_explicit_timestamp_tie(client, db):
    add_categories(db, 1)
    newer = ReviewHistory(
        id=2, review_id="edit", category_id=1, stars=10, tone="happy", sentiment="positive"
    )
    db.add(newer)
    db.flush()
    add_review(db, 1, 1, stars=3, review_id="edit", created_at=newer.created_at)
    db.commit()
    assert client.get("/reviews/trends").json()[0]["average_stars"] == 10
    assert client.get("/reviews/?category_id=1").json()["items"][0]["id"] == 2


def test_cursor_accepts_imported_signed_version_ids(client, db):
    add_categories(db, 1)
    for i in range(16):
        add_review(db, -i, 1)
    db.commit()
    first = client.get("/reviews/?category_id=1").json()
    second = client.get("/reviews/", params={"category_id": 1, "cursor": first["next_cursor"]})
    assert [row["id"] for row in second.json()["items"]] == [-15]


def test_cursor_preserves_sqlite_timestamps_without_fractional_seconds(client, db):
    add_categories(db, 1)
    db.connection().exec_driver_sql(
        "INSERT INTO review_history (id, review_id, category_id, stars, created_at, tone) "
        "VALUES (?, ?, 1, 7, '2025-01-02 12:00:00', 'neutral')",
        [(i, str(i)) for i in range(1, 18)],
    )
    db.commit()
    first = client.get("/reviews/?category_id=1").json()
    second = client.get("/reviews/", params={"category_id": 1, "cursor": first["next_cursor"]})
    assert [row["id"] for row in second.json()["items"]] == [2, 1]
    assert second.json()["next_cursor"] is None
