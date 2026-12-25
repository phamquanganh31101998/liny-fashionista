"""add illustrations

Revision ID: 448ff3e8d09f
Revises: 64f0200a5dfd
Create Date: 2026-12-25 03:22:31.346055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "448ff3e8d09f"
down_revision: str | Sequence[str] | None = "64f0200a5dfd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "illustrations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("item_ids", postgresql.ARRAY(sa.Uuid(), as_tuple=True), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("image_key", sa.Text(), nullable=True),
        sa.Column("is_mock", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'ready' OR image_key IS NOT NULL",
            name=op.f("ck_illustrations_ready_has_image"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'ready', 'failed')", name=op.f("ck_illustrations_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_illustrations")),
        sa.UniqueConstraint("item_ids", name=op.f("uq_illustrations_item_ids")),
    )


def downgrade() -> None:
    op.drop_table("illustrations")
