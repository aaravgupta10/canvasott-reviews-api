"""Run inside the API container against a freshly seeded Compose stack."""

from time import monotonic, sleep

import httpx
from sqlalchemy import select

from app.db import SessionLocal
from app.models import AccessLog


def check_demo():
    with httpx.Client(base_url="http://127.0.0.1:8000") as client:
        trends = client.get("/reviews/trends").raise_for_status().json()
        assert len(trends) == 5 and trends[0]["name"] == "Documentary"
        drama = next(row for row in trends if row["name"] == "Drama")
        assert (drama["total_reviews"], drama["average_stars"]) == (17, 8.0)

        path = "/reviews/"
        params = {"category_id": drama["id"]}
        first = client.get(path, params=params).raise_for_status().json()
        assert len(first["items"]) == 15 and first["next_cursor"]
        params["cursor"] = first["next_cursor"]
        last = client.get(path, params=params).raise_for_status().json()
        assert len(last["items"]) == 2 and last["next_cursor"] is None
        assert len({row["review_id"] for row in first["items"] + last["items"]}) == 17

    expected = ["GET /reviews/trends"] + [f"GET /reviews/?category_id={drama['id']}"] * 2
    deadline = monotonic() + 20
    while True:
        with SessionLocal() as db:
            logs = db.scalars(select(AccessLog.text).order_by(AccessLog.id)).all()
        if logs == expected:
            break
        if monotonic() >= deadline:
            raise AssertionError(f"Expected {expected}, found {logs}")
        sleep(0.2)
    print(
        "Verified the five trends, 17 distinct reviews across two pages and three log entries."
    )


if __name__ == "__main__":
    check_demo()
