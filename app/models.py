from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# SQLite needs the exact type name INTEGER for its auto-generated 64-bit rowid.
id_type = BigInteger().with_variant(Integer, "sqlite")


class Category(Base):
    __tablename__ = "category"
    __table_args__ = (CheckConstraint("length(name) <= 255", name="ck_category_name"),)

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    description: Mapped[str] = mapped_column(Text)


class ReviewHistory(Base):
    __tablename__ = "review_history"
    __table_args__ = (
        # SQLite permits fractional values in an INTEGER column and ignores VARCHAR lengths.
        CheckConstraint("stars IN (1,2,3,4,5,6,7,8,9,10)", name="ck_review_stars"),
        CheckConstraint("length(review_id) <= 255", name="ck_review_id"),
        CheckConstraint("length(tone) <= 255", name="ck_review_tone"),
        CheckConstraint("length(sentiment) <= 255", name="ck_review_sentiment"),
        Index("ix_review_version", "review_id", "created_at", "id"),
        Index("ix_review_category_page", "category_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    text: Mapped[str | None] = mapped_column(String)
    stars: Mapped[int]
    review_id: Mapped[str] = mapped_column(String(255))
    tone: Mapped[str | None] = mapped_column(String(255))
    sentiment: Mapped[str | None] = mapped_column(String(255))
    category_id: Mapped[int] = mapped_column(ForeignKey("category.id"))
    # Match SQLAlchemy's six fractional digits so equal SQLite timestamps sort identically.
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.strftime("%Y-%m-%d %H:%M:%f000", "now")
    )
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AccessLog(Base):
    __tablename__ = "access_log"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    text: Mapped[str] = mapped_column(String)
