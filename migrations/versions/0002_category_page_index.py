"""Use the category index for both filtering and page order."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # SQLite can commit index DDL before Alembic records the new revision.
    # Allow a retry if the process stops between those operations.
    op.create_index(
        "ix_review_category_page",
        "review_history",
        ["category_id", "created_at", "id"],
        if_not_exists=True,
    )
    op.drop_index("ix_review_history_category_id", table_name="review_history", if_exists=True)


def downgrade() -> None:
    op.create_index(
        "ix_review_history_category_id", "review_history", ["category_id"], if_not_exists=True
    )
    op.drop_index("ix_review_category_page", table_name="review_history", if_exists=True)
