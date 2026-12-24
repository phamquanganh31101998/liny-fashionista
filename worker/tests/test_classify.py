import ast
import base64
import io
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from app.classify import MOCK_SAMPLES, Category, Classification, mock_classify, to_data_url


def test_categories_match_the_api() -> None:
    models = Path(__file__).parents[2] / "api/app/models.py"
    enum = next(
        node
        for node in ast.parse(models.read_text()).body
        if isinstance(node, ast.ClassDef) and node.name == "Category"
    )
    in_api = {n.value.value for n in enum.body if isinstance(n, ast.Assign)}
    assert in_api == {c.value for c in Category}


def test_mock_is_stable_and_varied() -> None:
    images = [bytes([i]) for i in range(100)]
    results = [mock_classify(i) for i in images]
    assert results == [mock_classify(i) for i in images]
    assert len({r.category for r in results}) == len(MOCK_SAMPLES)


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
    "change", [{"category": "pyjamas"}, {"warmth": 6}, {"colors": []}, {"brand": "x"}]
)
def test_bad_results_are_rejected(change) -> None:
    with pytest.raises(ValidationError):
        Classification.model_validate(MOCK_SAMPLES[0].model_dump() | change)
