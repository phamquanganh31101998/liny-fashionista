import unicodedata
import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select, update

from app.db import Db
from app.models import Category, CategoryKind, Item, ItemStatus
from app.schemas import CategoryIn, CategoryOut

router = APIRouter(prefix="/categories", tags=["categories"])

KIND_ORDER = list(CategoryKind)


def get_category(category_id: uuid.UUID, db: Db) -> Category:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy loại này")
    return category


def same_name(a: str, b: str) -> bool:
    return unicodedata.normalize("NFC", a).casefold() == unicodedata.normalize("NFC", b).casefold()


def save(category: Category, body: CategoryIn, db: Db) -> CategoryOut:
    """Lưu tên, vai trò và các món thêm vào hoặc bỏ ra, tất cả cùng lúc hoặc không gì cả."""
    others = db.scalars(select(Category).where(Category.id != category.id))
    if any(same_name(body.name, other.name) for other in others):
        raise HTTPException(status.HTTP_409_CONFLICT, "Đã có loại tên này rồi")
    category.name, category.kind = body.name, body.kind
    db.add(category)
    db.flush()

    if body.remove_item_ids:
        # Chỉ bỏ món đang ở đúng loại này: người kia có thể vừa chuyển nó sang loại khác.
        db.execute(
            update(Item)
            .where(Item.id.in_(body.remove_item_ids), Item.category_id == category.id)
            .values(category_id=None)
        )
    if body.add_item_ids:
        # Món đang xử lý thì chưa đổi được, vì worker sắp ghi vào. Món vừa bị xoá thì bỏ qua.
        db.execute(
            update(Item)
            .where(Item.id.in_(body.add_item_ids), Item.status == ItemStatus.READY)
            .values(category_id=category.id)
        )
    db.commit()
    count = select(func.count()).select_from(Item).where(Item.category_id == category.id)
    return CategoryOut(
        id=category.id, name=category.name, kind=category.kind, item_count=db.scalar(count)
    )


@router.get("")
def list_categories(db: Db) -> list[CategoryOut]:
    rows = db.execute(
        select(Category, func.count(Item.id))
        .outerjoin(Item, Item.category_id == Category.id)
        .group_by(Category.id)
        .order_by(Category.created_at, Category.name)
    ).all()
    out = [CategoryOut(id=c.id, name=c.name, kind=c.kind, item_count=n) for c, n in rows]
    return sorted(out, key=lambda category: KIND_ORDER.index(category.kind))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, db: Db) -> CategoryOut:
    return save(Category(id=uuid.uuid4()), body, db)


@router.put("/{category_id}")
def update_category(category_id: uuid.UUID, body: CategoryIn, db: Db) -> CategoryOut:
    return save(get_category(category_id, db), body, db)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, db: Db) -> None:
    """Các món trong loại không bị xoá, chỉ thành chưa phân loại."""
    db.delete(get_category(category_id, db))
    db.commit()
