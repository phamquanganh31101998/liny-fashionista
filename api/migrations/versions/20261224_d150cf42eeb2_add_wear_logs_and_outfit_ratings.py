"""add wear logs and outfit ratings

Revision ID: d150cf42eeb2
Revises: f964d74e196b
Create Date: 2026-12-24 17:14:51.132200
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d150cf42eeb2"
down_revision: str | Sequence[str] | None = "f964d74e196b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outfit_ratings",
        sa.Column("item_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("liked", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("item_ids", name=op.f("pk_outfit_ratings")),
    )
    op.create_table(
        "wear_logs",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("item_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("day", "item_ids", name=op.f("pk_wear_logs")),
    )


def downgrade() -> None:
    op.drop_table("wear_logs")
    op.drop_table("outfit_ratings")
