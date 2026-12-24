import base64
import io

import pytest
from PIL import Image
from pydantic import ValidationError

from app import ai
from app.classify import MOCK_SAMPLES, Classification, classify, mock_classify, to_data_url
from app.db import Category

CATEGORIES = [Category("id-1", "Áo hai dây", "top"), Category("id-2", "Giày", "shoes")]


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch):
    """answers(n): AI chọn loại số n."""

    def set_answer(number: int) -> None:
        answer = Classification(category=number, **MOCK_SAMPLES[0][1])
        monkeypatch.setattr(ai, "run", lambda *_, **__: answer)

    return set_answer


@pytest.mark.parametrize(
    ("number", "category_id"), [(1, "id-1"), (2, "id-2"), (0, None), (3, None)]
)
def test_answer_becomes_a_real_category(answers, number, category_id) -> None:
    answers(number)
    fields = classify("1", b"image", CATEGORIES)
    assert fields == MOCK_SAMPLES[0][1] | {"category_id": category_id}


def test_works_without_any_category(answers) -> None:
    answers(1)
    assert classify("1", b"image", [])["category_id"] is None


def test_mock_is_stable_and_varied() -> None:
    images = [bytes([i]) for i in range(100)]
    results = [mock_classify(i, CATEGORIES) for i in images]
    assert results == [mock_classify(i, CATEGORIES) for i in images]
    assert len({r.colors[0] + str(r.pattern) for r in results}) > 5
    assert {r.category for r in results} == {0, 2}  # chỉ "Giày" trùng tên với mẫu


def test_photo_is_shrunk_and_put_on_grey() -> None:
    """Áo đen giữa nền trong suốt: nền phải khác màu áo, không thì áo biến mất."""
    cutout = Image.new("RGBA", (2000, 1000), (0, 0, 0, 0))
    cutout.paste((0, 0, 0, 255), (500, 250, 1500, 750))
    out = io.BytesIO()
    cutout.save(out, "WEBP", lossless=True)

    url = to_data_url(out.getvalue())

    image = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
    assert image.size == (1024, 512)
    assert image.getpixel((5, 5))[0] > 150 and image.getpixel((512, 256))[0] < 20


@pytest.mark.parametrize(
    "change", [{"category": -1}, {"warmth": 6}, {"colors": []}, {"brand": "x"}]
)
def test_bad_results_are_rejected(change) -> None:
    with pytest.raises(ValidationError):
        Classification.model_validate({"category": 1} | MOCK_SAMPLES[0][1] | change)
