import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import delete, select

from app import queue, storage
from app.categories import get_category
from app.db import Db
from app.images import UnsupportedImage, normalize
from app.models import Illustration, Item, ItemStatus
from app.schemas import ItemOut, ItemPatch

log = logging.getLogger(__name__)
router = APIRouter(prefix="/items", tags=["items"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # nginx chặn ở 11MB, nên API là nơi trả lỗi rõ ràng


def get_item(item_id: uuid.UUID, db: Db) -> Item:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy món đồ")
    return item


FoundItem = Annotated[Item, Depends(get_item)]


def delete_files(*keys: str | None) -> None:
    """Xoá ảnh sau khi đã xoá bản ghi. Lỗi thì chỉ còn file thừa, không làm hỏng yêu cầu."""
    for key in filter(None, keys):
        try:
            storage.delete(key)
        except Exception:
            log.exception("Không xoá được file %s", key)


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def create_item(
    image: UploadFile, db: Db, category_id: Annotated[uuid.UUID | None, Form()] = None
) -> ItemOut:
    """Có `category_id` thì giữ đúng loại đó, AI chỉ điền phần còn lại."""
    category = get_category(category_id, db) if category_id else None
    data = image.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Ảnh tối đa 10MB")
    try:
        jpeg = normalize(data)
    except UnsupportedImage as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc

    item_id = uuid.uuid4()
    item = Item(id=item_id, image_key=f"original/{item_id}.jpg", category=category)
    storage.put(item.image_key, jpeg, "image/jpeg")
    db.add(item)
    # Lưu xong mới gửi job, để worker chắc chắn đọc được món đồ.
    db.commit()
    try:
        queue.enqueue_item(item_id)
    except Exception as exc:
        # Không có job thì món đồ sẽ chờ mãi: bỏ luôn để người dùng gửi lại.
        log.exception("Không gửi được job cho món đồ %s", item_id)
        db.delete(item)
        db.commit()
        delete_files(item.image_key)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Chưa xử lý được ảnh, thử lại sau"
        ) from exc
    return ItemOut.model_validate(item)


@router.get("")
def list_items(db: Db, category_id: uuid.UUID | None = None) -> list[ItemOut]:
    query = select(Item).order_by(Item.created_at.desc(), Item.id)
    if category_id is not None:
        query = query.where(Item.category_id == category_id)
    return [ItemOut.model_validate(item) for item in db.scalars(query)]


@router.get("/{item_id}")
def read_item(item: FoundItem) -> ItemOut:
    return ItemOut.model_validate(item)


def image_response(key: str | None, media_type: str) -> Response:
    data = storage.get(key) if key else None
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy ảnh")
    # Ảnh không bao giờ đổi, nhưng chỉ được cache trên máy người dùng.
    return Response(
        data, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"}
    )


@router.get("/{item_id}/image", response_class=Response)
def read_image(item: FoundItem) -> Response:
    return image_response(item.image_key, "image/jpeg")


@router.get("/{item_id}/cutout", response_class=Response)
def read_cutout(item: FoundItem) -> Response:
    """Ảnh đã tách nền. 404 khi worker chưa làm xong (`has_cutout` là false)."""
    return image_response(item.cutout_key, "image/webp")


@router.patch("/{item_id}")
def update_item(item: FoundItem, patch: ItemPatch, db: Db) -> ItemOut:
    if item.status != ItemStatus.READY:
        # Worker sắp ghi đè, nên sửa lúc này sẽ mất.
        raise HTTPException(status.HTTP_409_CONFLICT, "Món đồ chưa xử lý xong, chưa sửa được")
    values = patch.model_dump(exclude_unset=True)
    if "category_id" in values:
        category_id = values.pop("category_id")
        item.category = get_category(category_id, db) if category_id else None
    for name, value in values.items():
        setattr(item, name, value)
    db.commit()
    return ItemOut.model_validate(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: uuid.UUID, db: Db) -> None:
    # Xoá và lấy đường dẫn ảnh trong một câu lệnh: worker có thể vừa thêm ảnh tách nền.
    keys = db.execute(
        delete(Item).where(Item.id == item_id).returning(Item.image_key, Item.cutout_key)
    ).one_or_none()
    if keys is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy món đồ")
    # Bộ có món này không hiện nữa, nên tranh của nó cũng thành thừa.
    drawings = db.scalars(
        delete(Illustration)
        .where(Illustration.item_ids.contains([item_id]))
        .returning(Illustration.image_key)
    ).all()
    db.commit()
    delete_files(*keys, *drawings)
