import base64

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.models import Category, ReviewHistory

PAGE_SIZE = 15


def is_latest():
    """Exclude a version if *any* category has a newer version of the same review."""
    newer = aliased(ReviewHistory)
    return (
        ~select(newer.id)
        .where(
            newer.review_id == ReviewHistory.review_id,
            tuple_(newer.created_at, newer.id)
            > tuple_(ReviewHistory.created_at, ReviewHistory.id),
        )
        .exists()
    )


def top_categories(db: Session):
    average = func.avg(ReviewHistory.stars).label("average_stars")
    statement = (
        select(
            Category.id,
            Category.name,
            Category.description,
            average,
            func.count(ReviewHistory.id).label("total_reviews"),
        )
        .join(ReviewHistory)
        .where(is_latest())
        .group_by(Category.id, Category.name, Category.description)
        .order_by(average.desc(), Category.id)
        .limit(5)
    )
    return db.execute(statement).mappings().all()


class InvalidCursor(ValueError):
    pass


def encode_cursor(row: ReviewHistory) -> str:
    return base64.urlsafe_b64encode(f"{row.category_id}:{row.id}".encode()).decode()


def decode_cursor(cursor: str, category_id: int) -> int:
    # Reject oversized inputs before decoding, with the same 400 as other bad cursors.
    if len(cursor) > 128:
        raise InvalidCursor
    try:
        raw = base64.b64decode(cursor, altchars=b"-_", validate=True)
        _, version = raw.split(b":")
        version_id = int(version)
    except ValueError as exc:
        raise InvalidCursor from exc
    if raw != f"{category_id}:{version_id}".encode() or not -(2**63) <= version_id < 2**63:
        raise InvalidCursor
    return version_id


def review_page(db: Session, category_id: int, cursor: str | None):
    row = ReviewHistory
    statement = select(row).where(row.category_id == category_id, is_latest())
    if cursor is not None:
        # The history version is an immutable anchor, even if the review is edited.
        version_id = decode_cursor(cursor, category_id)
        # Compare the stored values directly. A Python datetime round trip can
        # add fractional digits to SQLite timestamps written by other clients.
        anchor = aliased(ReviewHistory)
        boundary = select(anchor.created_at, anchor.id).where(
            anchor.id == version_id, anchor.category_id == category_id
        )
        if not db.scalar(select(boundary.exists())):
            raise InvalidCursor
        statement = statement.where(tuple_(row.created_at, row.id) < boundary.scalar_subquery())

    rows = db.scalars(
        statement.order_by(row.created_at.desc(), row.id.desc()).limit(PAGE_SIZE + 1)
    ).all()
    cursor_out = encode_cursor(rows[PAGE_SIZE - 1]) if len(rows) > PAGE_SIZE else None
    return rows[:PAGE_SIZE], cursor_out
