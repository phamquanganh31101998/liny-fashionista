import io
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import queue, storage
from app.auth import require_user
from app.db import get_db
from app.items import MAX_UPLOAD_BYTES
from app.main import app
from app.models import Item, ItemStatus
from tests.conftest import default_category, ready_item

GPS_IFD = 0x8825
ORIENTATION = 0x0112


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """Bucket giả trong RAM. Storage thật được kiểm tra bằng scripts/smoke.sh."""
    files: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "put", lambda key, data, _: files.__setitem__(key, data))
    monkeypatch.setattr(storage, "get", files.get)
    monkeypatch.setattr(storage, "delete", lambda key: files.pop(key, None))
    return files


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "enqueue_item", jobs.append)
    return jobs


@pytest.fixture
def client(db: Session, files: dict, jobs: list) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: None  # test_auth.py lo phần đăng nhập
    yield TestClient(app)
    app.dependency_overrides.clear()


def photo(fmt: str = "JPEG", size: tuple[int, int] = (40, 20), mode: str = "RGB", **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, "red" if mode == "RGB" else 0).save(out, fmt, **save)
    return out.getvalue()


def upload(client: TestClient, data: bytes):
    return client.post("/items", files={"image": ("anh", data)})


def add(db: Session, **overrides: object) -> Item:
    item = ready_item(**overrides)
    db.add(item)
    db.commit()
    return item


# --- Upload ---


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF"])
def test_upload_stores_a_jpeg_and_queues_a_job(client, db, files, jobs, fmt) -> None:
    response = upload(client, photo(fmt))

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert [str(job) for job in jobs] == [body["id"]]
    item = db.scalars(select(Item)).one()
    assert Image.open(io.BytesIO(files[item.image_key])).format == "JPEG"


def test_upload_removes_gps_and_fixes_rotation(client, files) -> None:
    exif = Image.Exif()
    exif[ORIENTATION] = 6  # chụp dọc
    exif.get_ifd(GPS_IFD)[2] = (21.0, 1.0, 42.0)
    data = photo(size=(40, 20), exif=exif)
    assert Image.open(io.BytesIO(data)).getexif().get_ifd(GPS_IFD)  # ảnh gửi lên có GPS thật

    upload(client, data)

    saved = Image.open(io.BytesIO(next(iter(files.values()))))
    assert saved.size == (20, 40)
    assert not saved.getexif()


def test_upload_shrinks_big_photos(client, files) -> None:
    upload(client, photo(size=(4000, 3000)))
    assert Image.open(io.BytesIO(next(iter(files.values())))).size == (2048, 1536)


def test_transparent_background_becomes_white(client, files) -> None:
    upload(client, photo("PNG", mode="RGBA"))
    assert Image.open(io.BytesIO(next(iter(files.values())))).getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"khong phai anh", id="text"),
        pytest.param(b"", id="empty"),
        pytest.param(photo("GIF"), id="gif"),
        pytest.param(photo(size=(400, 400))[:400], id="truncated"),
        pytest.param(photo("PNG", size=(8000, 7000)), id="too-many-pixels"),
    ],
)
def test_bad_images_are_rejected(client, db, files, jobs, data) -> None:
    assert upload(client, data).status_code == 415
    assert not files and not jobs
    assert db.scalar(select(func.count()).select_from(Item)) == 0


def test_too_big_file_is_rejected(client, files) -> None:
    assert upload(client, b"x" * (MAX_UPLOAD_BYTES + 1)).status_code == 413
    assert not files


def test_missing_file(client) -> None:
    assert client.post("/items").status_code == 422


def test_nothing_is_left_behind_when_the_queue_is_down(client, db, files, monkeypatch) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    monkeypatch.setattr(queue, "enqueue_item", broken)

    assert upload(client, photo()).status_code == 503
    assert not files
    assert db.scalar(select(func.count()).select_from(Item)) == 0


# --- Xem ---


def test_list_is_newest_first_and_filters_by_category(client, db) -> None:
    category = default_category(db, "Giày")
    shoes = add(db, category=category)
    other = add(db)

    items = client.get("/items").json()
    assert [i["id"] for i in items] == [str(other.id), str(shoes.id)]
    assert [i["category"] for i in items] == [None, {"id": str(category.id), "name": "Giày"}]
    filtered = client.get("/items", params={"category_id": str(category.id)}).json()
    assert [i["id"] for i in filtered] == [str(shoes.id)]


def test_read_item_and_image(client) -> None:
    item_id = upload(client, photo()).json()["id"]

    assert client.get(f"/items/{item_id}").json()["id"] == item_id
    image = client.get(f"/items/{item_id}/image")
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content.startswith(b"\xff\xd8")


def test_cutout_appears_when_the_worker_is_done(client, db, files) -> None:
    item_id = upload(client, photo()).json()["id"]
    assert client.get(f"/items/{item_id}").json()["has_cutout"] is False
    assert client.get(f"/items/{item_id}/cutout").status_code == 404

    item = db.get(Item, uuid.UUID(item_id))
    item.cutout_key = "cutout/x.webp"
    files["cutout/x.webp"] = b"webp"
    db.commit()

    assert client.get(f"/items/{item_id}").json()["has_cutout"] is True
    assert client.get(f"/items/{item_id}/cutout").content == b"webp"


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", ""), ("GET", "/image"), ("GET", "/cutout"), ("PATCH", ""), ("DELETE", "")],
)
def test_unknown_item_is_404(client, method, path) -> None:
    body = {"warmth": 3} if method == "PATCH" else None
    assert client.request(method, f"/items/{uuid.uuid4()}{path}", json=body).status_code == 404


# --- Sửa, xoá ---


def test_patch_changes_only_the_given_fields(client, db) -> None:
    item = add(db, category=default_category(db, "Áo phao"), warmth=5, pattern="kẻ")
    jacket = str(default_category(db, "Áo khoác").id)

    body = client.patch(
        f"/items/{item.id}", json={"category_id": jacket, "colors": [" xanh "], "pattern": None}
    ).json()

    assert body["category"] == {"id": jacket, "name": "Áo khoác"}
    assert (body["colors"], body["pattern"], body["warmth"]) == (["xanh"], None, 5)

    assert client.patch(f"/items/{item.id}", json={"warmth": 2}).json()["category"]["id"] == jacket
    body = client.patch(f"/items/{item.id}", json={"category_id": None}).json()
    assert body["category"] is None


def test_unknown_category_is_rejected(client, db, files) -> None:
    unknown = str(uuid.uuid4())
    item = add(db)
    assert client.patch(f"/items/{item.id}", json={"category_id": unknown}).status_code == 404
    data = {"category_id": unknown}
    response = client.post("/items", files={"image": ("anh", photo())}, data=data)
    assert response.status_code == 404
    assert not files


def test_upload_can_choose_the_category(client, db) -> None:
    category = default_category(db, "Quần đùi")
    data = {"category_id": str(category.id)}
    body = client.post("/items", files={"image": ("anh", photo())}, data=data).json()
    assert body["category"]["name"] == "Quần đùi"
    assert db.scalars(select(Item.category_id)).one() == category.id


@pytest.mark.parametrize(
    "body",
    [
        {"category_id": "pyjamas"},
        {"warmth": 6},
        {"warmth": None},
        {"colors": [""]},
        {"status": "failed"},
    ],
)
def test_bad_patch_is_rejected(client, db, body) -> None:
    item = add(db)
    assert client.patch(f"/items/{item.id}", json=body).status_code == 422


@pytest.mark.parametrize("status", [ItemStatus.PENDING, ItemStatus.PROCESSING, ItemStatus.FAILED])
def test_cannot_patch_an_unfinished_item(client, db, status) -> None:
    item = add(db, status=status)
    assert client.patch(f"/items/{item.id}", json={"warmth": 3}).status_code == 409


def test_delete_removes_row_and_files(client, db, files) -> None:
    item = add(db)
    files |= {item.image_key: b"1", item.cutout_key: b"2"}

    assert client.delete(f"/items/{item.id}").status_code == 204
    assert client.get(f"/items/{item.id}").status_code == 404
    assert not files
