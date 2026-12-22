from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from kombu.exceptions import OperationalError
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.db import get_db
from app.enrichment import ModelUnavailable, enrich
from app.queries import InvalidCursor, review_page, top_categories
from app.tasks import log_access

app = FastAPI(title="Review trends")
Database = Annotated[Session, Depends(get_db)]


class Trend(BaseModel):
    id: int
    name: str
    description: str
    average_stars: float
    total_reviews: int


class Review(BaseModel):
    id: int
    text: str | None
    stars: int
    review_id: str
    created_at: datetime
    tone: str | None
    sentiment: str | None
    category_id: int


class Page(BaseModel):
    items: list[Review]
    next_cursor: str | None


def enqueue_log(text: str):
    try:
        log_access.delay(text)
    except (OperationalError, RedisError) as exc:
        raise HTTPException(503, "Access log queue unavailable") from exc


@app.get("/reviews/trends", response_model=list[Trend])
def trends(db: Database):
    enqueue_log("GET /reviews/trends")
    return top_categories(db)


@app.get("/reviews/", response_model=Page)
def reviews(
    db: Database,
    category_id: Annotated[int, Query(gt=0, lt=2**63)],
    cursor: Annotated[str | None, Query(max_length=128)] = None,
):
    try:
        rows, next_cursor = review_page(db, category_id, cursor)
    except InvalidCursor as exc:
        raise HTTPException(400, "Invalid cursor for this category") from exc

    enqueue_log(f"GET /reviews/?category_id={category_id}")
    try:
        enrich(db, rows)
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"items": rows, "next_cursor": next_cursor}
