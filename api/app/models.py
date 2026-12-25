"""Bảng trong Postgres. Sửa file này xong thì tạo migration: make migration m="mô tả"."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class ItemStatus(StrEnum):
    PENDING = "pending"  # đã lưu ảnh, chờ worker
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class SuggestionStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class IllustrationStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class FeedbackKind(StrEnum):
    BUG = "bug"
    IDEA = "idea"


class FeedbackStatus(StrEnum):
    PENDING = "pending"  # đã lưu, chưa lên Trello
    SENT = "sent"
    FAILED = "failed"


class CategoryKind(StrEnum):
    """Vai trò của một loại trong bộ đồ, theo thứ tự hiện trong app. Người dùng đặt tên loại tuỳ ý,
    còn phần gợi ý dựa vào vai trò để biết một bộ đã đủ món chưa."""

    TOP = "top"  # áo mặc trong
    OUTER = "outer"  # áo khoác ngoài
    BOTTOM = "bottom"  # quần, chân váy
    DRESS = "dress"  # váy liền
    SHOES = "shoes"
    BAG = "bag"
    ACCESSORY = "accessory"


def one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class Base(DeclarativeBase):
    # Thời gian luôn kèm múi giờ (timestamptz).
    type_annotation_map = {datetime: DateTime(timezone=True)}
    # Đặt tên cố định cho ràng buộc, để migration sau này sửa hoặc xoá được theo tên.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Category(Base):
    """Loại quần áo. Migration tạo sẵn vài loại, người dùng thêm, sửa, xoá được hết."""

    __tablename__ = "categories"
    __table_args__ = (CheckConstraint(one_of("kind", CategoryKind), name="kind"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Item(Base):
    """Một món đồ trong tủ. Các cột từ `category_id` trở đi do AI điền, người dùng sửa được."""

    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint(one_of("status", ItemStatus), name="status"),
        CheckConstraint("warmth BETWEEN 1 AND 5", name="warmth"),
        CheckConstraint("formality BETWEEN 1 AND 5", name="formality"),
        # Món đã sẵn sàng thì phải đủ thông tin, riêng loại thì được để trống (chưa phân loại).
        CheckConstraint(
            "status <> 'ready' OR (cutout_key IS NOT NULL AND warmth IS NOT NULL"
            " AND formality IS NOT NULL AND rain_ok IS NOT NULL)",
            name="ready_is_complete",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    status: Mapped[str] = mapped_column(Text, server_default=ItemStatus.PENDING.value)
    error: Mapped[str | None] = mapped_column(Text)  # lý do khi status = failed

    # Đường dẫn trong bucket, không phải URL.
    image_key: Mapped[str] = mapped_column(Text)  # ảnh gốc
    cutout_key: Mapped[str | None] = mapped_column(Text)  # ảnh đã tách nền

    # Người dùng chọn lúc chụp thì có sẵn, worker không ghi đè.
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    colors: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    pattern: Mapped[str | None] = mapped_column(Text)  # hoạ tiết
    warmth: Mapped[int | None] = mapped_column(SmallInteger)  # 1 mát → 5 rất ấm
    formality: Mapped[int | None] = mapped_column(SmallInteger)  # 1 ở nhà → 5 trang trọng
    rain_ok: Mapped[bool | None]

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    # passive_deletes: xoá loại thì để database tự gỡ khỏi món đồ.
    category: Mapped[Category | None] = relationship(lazy="joined", passive_deletes=True)

    @property
    def has_cutout(self) -> bool:
        return self.cutout_key is not None


class User(Base):
    """Người đăng nhập được. Mọi tài khoản dùng chung một tủ đồ."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    username: Mapped[str] = mapped_column(Text, unique=True)  # luôn là chữ thường
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LoginSession(Base):
    """Một thiết bị đang đăng nhập. Xoá dòng là thiết bị đó bị đăng xuất."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Suggestion(Base):
    """Một lần hỏi "hôm nay mặc gì", kèm hoàn cảnh lúc hỏi và các bộ đồ AI chọn."""

    __tablename__ = "suggestions"
    __table_args__ = (
        CheckConstraint(one_of("status", SuggestionStatus), name="status"),
        CheckConstraint(
            "status <> 'ready' OR jsonb_array_length(outfits) > 0", name="ready_has_outfits"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    status: Mapped[str] = mapped_column(Text, server_default=SuggestionStatus.PENDING.value)
    error: Mapped[str | None] = mapped_column(Text)
    day: Mapped[date]  # theo giờ Việt Nam
    wish: Mapped[str] = mapped_column(Text)  # có thể rỗng
    holiday: Mapped[str | None] = mapped_column(Text)
    # none_as_null: thiếu thời tiết thì lưu NULL, không phải chữ 'null' của JSON.
    weather: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # [{"title", "reason", "item_ids"}]. Món đồ có thể đã bị xoá sau đó.
    outfits: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


# Các món của một bộ, luôn sắp xếp để cùng một bộ thì giống hệt nhau.
# as_tuple: SQLAlchemy cần khoá chính băm được, mà list thì không.
ITEM_IDS = ARRAY(Uuid, as_tuple=True)


class WearLog(Base):
    """Bộ đồ đã mặc trong một ngày. Món bị xoá khỏi tủ thì lịch sử vẫn còn."""

    __tablename__ = "wear_logs"

    day: Mapped[date] = mapped_column(primary_key=True)  # theo giờ Việt Nam
    item_ids: Mapped[tuple[uuid.UUID, ...]] = mapped_column(ITEM_IDS, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class OutfitRating(Base):
    """Thích hay không thích một bộ đồ. Không có dòng nào nghĩa là chưa đánh giá."""

    __tablename__ = "outfit_ratings"

    item_ids: Mapped[tuple[uuid.UUID, ...]] = mapped_column(ITEM_IDS, primary_key=True)
    liked: Mapped[bool]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Illustration(Base):
    """Tranh nhân vật đầu mèo mặc một bộ đồ. Mỗi bộ một tranh, vẽ rồi thì dùng lại vì tốn tiền.
    Vẽ lại là xoá dòng cũ và tạo dòng mới, nên tranh của một id không bao giờ đổi."""

    __tablename__ = "illustrations"
    __table_args__ = (
        CheckConstraint(one_of("status", IllustrationStatus), name="status"),
        CheckConstraint("status <> 'ready' OR image_key IS NOT NULL", name="ready_has_image"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    item_ids: Mapped[tuple[uuid.UUID, ...]] = mapped_column(ITEM_IDS, unique=True)
    status: Mapped[str] = mapped_column(Text, server_default=IllustrationStatus.PENDING.value)
    error: Mapped[str | None] = mapped_column(Text)
    image_key: Mapped[str | None] = mapped_column(Text)
    is_mock: Mapped[bool] = mapped_column(server_default=text("false"))  # tranh giả, vẽ lại được
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Feedback(Base):
    """Góp ý gửi từ app. Lưu ở đây trước rồi worker mới đưa lên Trello, nên Trello hỏng cũng không
    mất góp ý nào."""

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(one_of("kind", FeedbackKind), name="kind"),
        CheckConstraint(one_of("status", FeedbackStatus), name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    kind: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(Text)  # chép lại, để xoá tài khoản thì góp ý vẫn còn
    status: Mapped[str] = mapped_column(Text, server_default=FeedbackStatus.PENDING.value)
    error: Mapped[str | None] = mapped_column(Text)
    card_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AiCall(Base):
    """Mỗi lần gọi AI một dòng, kể cả lần lỗi, để biết tiền đi đâu."""

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # Xoá món đồ thì vẫn giữ lại chi phí.
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    purpose: Mapped[str] = mapped_column(Text)  # classify, suggest, draw
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), server_default="0")
    duration_ms: Mapped[int]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
