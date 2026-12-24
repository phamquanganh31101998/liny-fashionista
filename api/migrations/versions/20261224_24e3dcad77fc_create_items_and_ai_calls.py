"""create items and ai_calls

Revision ID: 24e3dcad77fc
Revises:
Create Date: 2026-12-24 11:23:39.429557
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "24e3dcad77fc"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("image_key", sa.Text(), nullable=False),
        sa.Column("cutout_key", sa.Text(), nullable=True),
        sa.Column("category", sa.Text(), nullable=True),
        sa.Column(
            "colors", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("pattern", sa.Text(), nullable=True),
        sa.Column("warmth", sa.SmallInteger(), nullable=True),
        sa.Column("formality", sa.SmallInteger(), nullable=True),
        sa.Column("rain_ok", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('t_shirt', 'long_sleeve', 'sweater', 'jacket', 'puffer', 'trousers', 'jeans', 'skirt', 'dress', 'shoes', 'bag', 'accessory')",
            name=op.f("ck_items_category"),
        ),
        sa.CheckConstraint(
            "status <> 'ready' OR (cutout_key IS NOT NULL AND category IS NOT NULL AND warmth IS NOT NULL AND formality IS NOT NULL AND rain_ok IS NOT NULL)",
            name=op.f("ck_items_ready_is_complete"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'failed')", name=op.f("ck_items_status")
        ),
        sa.CheckConstraint("formality BETWEEN 1 AND 5", name=op.f("ck_items_formality")),
        sa.CheckConstraint("warmth BETWEEN 1 AND 5", name=op.f("ck_items_warmth")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_items")),
    )
    op.create_table(
        "ai_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=10, scale=6), server_default="0", nullable=False
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_ai_calls_item_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_calls")),
    )


def downgrade() -> None:
    op.drop_table("ai_calls")
    op.drop_table("items")
