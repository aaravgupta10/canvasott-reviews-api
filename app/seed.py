"""Tiny, deterministic dataset for local demonstrations."""

import argparse
from datetime import datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Category, ReviewHistory

CATEGORIES = [
    ("Drama", "Character-driven stories", 8),
    ("Comedy", "Sitcoms and stand-up", 9),
    ("Documentary", "True stories", 10),
    ("Thriller", "Mysteries and suspense", 7),
    ("Animation", "Animated features", 8),
    ("Action", "Adventure films", 6),
]


def seed(unlabelled: bool = False):
    with SessionLocal.begin() as db:
        if db.scalar(select(Category.id).limit(1)) is not None:
            print("Categories already exist. Skipping demo data.")
            return
        start = datetime(2026, 1, 1, 12)
        for name, description, stars in CATEGORIES:
            category = Category(name=name, description=description)
            db.add(category)
            db.flush()
            for i in range(17 if name == "Drama" else 1):
                needs_labels = unlabelled and name == "Drama" and i == 16
                db.add(
                    ReviewHistory(
                        review_id=f"{name}-{i}",
                        text=f"The {name.lower()} selection is worth a watch.",
                        stars=stars,
                        category_id=category.id,
                        created_at=start + timedelta(minutes=i),
                        tone=None if needs_labels else "appreciative",
                        sentiment=None if needs_labels else "positive",
                    )
                )
            if name == "Drama":
                db.add(
                    ReviewHistory(
                        review_id="Drama-0",
                        text="The opening was too slow.",
                        stars=2,
                        category_id=category.id,
                        created_at=start - timedelta(days=1),
                        tone="disappointed",
                        sentiment="negative",
                    )
                )
    print("Added 6 categories and 23 versions of 22 reviews.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unlabelled", action="store_true", help="Leave one review for OpenAI")
    seed(parser.parse_args().unlabelled)
