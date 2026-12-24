"""add categories: loại quần áo từ danh sách cố định thành bảng người dùng tự quản lý

Revision ID: b7d2f4a91c36
Revises: d150cf42eeb2
Create Date: 2026-12-24 17:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d2f4a91c36"
down_revision: str | Sequence[str] | None = "d150cf42eeb2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (tên, vai trò trong bộ đồ, giá trị cũ trong items.category)
DEFAULTS = [
    ("Áo cộc tay", "top", "t_shirt"),
    ("Áo dài tay", "top", "long_sleeve"),
    ("Áo len", "top", "sweater"),
    ("Áo khoác", "outer", "jacket"),
    ("Áo phao", "outer", "puffer"),
    ("Quần âu", "bottom", "trousers"),
    ("Quần jean", "bottom", "jeans"),
    ("Quần đùi", "bottom", None),
    ("Chân váy", "bottom", "skirt"),
    ("Váy liền", "dress", "dress"),
    ("Giày", "shoes", "shoes"),
    ("Túi", "bag", "bag"),
    ("Phụ kiện", "accessory", "accessory"),
]
# Khi quay lại bản cũ: loại tự tạo thì về giá trị gần nhất theo vai trò.
OLD_BY_KIND = {
    "top": "t_shirt",
    "outer": "jacket",
    "bottom": "trousers",
    "dress": "dress",
    "shoes": "shoes",
    "bag": "bag",
    "accessory": "accessory",
}
READY = (
    "status <> 'ready' OR (cutout_key IS NOT NULL{} AND warmth IS NOT NULL"
    " AND formality IS NOT NULL AND rain_ok IS NOT NULL)"
)


def upgrade() -> None:
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('top', 'outer', 'bottom', 'dress', 'shoes', 'bag', 'accessory')",
            name=op.f("ck_categories_kind"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("name", name=op.f("uq_categories_name")),
    )
    op.bulk_insert(categories, [{"name": name, "kind": kind} for name, kind, _ in DEFAULTS])

    op.add_column("items", sa.Column("category_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_items_category_id"),
        "items",
        "categories",
        ["category_id"],
        ["id"],
        ondelete="SET NULL",
    )
    for name, _, old in DEFAULTS:
        if old:
            op.execute(
                sa.text(
                    "UPDATE items SET category_id = (SELECT id FROM categories WHERE name = :name)"
                    " WHERE category = :old"
                ).bindparams(name=name, old=old)
            )
    op.drop_constraint(op.f("ck_items_ready_is_complete"), "items")
    op.drop_constraint(op.f("ck_items_category"), "items")
    op.drop_column("items", "category")
    op.create_check_constraint(op.f("ck_items_ready_is_complete"), "items", READY.format(""))


def downgrade() -> None:
    op.add_column("items", sa.Column("category", sa.Text(), nullable=True))
    for kind, old in OLD_BY_KIND.items():
        op.execute(
            sa.text(
                "UPDATE items SET category = :old FROM categories c"
                " WHERE c.id = category_id AND c.kind = :kind"
            ).bindparams(old=old, kind=kind)
        )
    for name, _, old in DEFAULTS:
        if old:
            op.execute(
                sa.text(
                    "UPDATE items SET category = :old FROM categories c"
                    " WHERE c.id = category_id AND c.name = :name"
                ).bindparams(old=old, name=name)
            )
    # Bản cũ bắt buộc món đã sẵn sàng phải có loại.
    op.execute(
        "UPDATE items SET category = 'accessory' WHERE status = 'ready' AND category IS NULL"
    )
    op.drop_constraint(op.f("ck_items_ready_is_complete"), "items")
    op.create_check_constraint(
        op.f("ck_items_ready_is_complete"), "items", READY.format(" AND category IS NOT NULL")
    )
    old_values = ", ".join(f"'{old}'" for _, _, old in DEFAULTS if old)
    op.create_check_constraint(op.f("ck_items_category"), "items", f"category IN ({old_values})")
    op.drop_constraint(op.f("fk_items_category_id"), "items", type_="foreignkey")
    op.drop_column("items", "category_id")
    op.drop_table("categories")
