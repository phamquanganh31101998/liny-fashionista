"""Model giả. Model thật nặng 170MB, được kiểm tra trong image bằng scripts/smoke.sh."""

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app import cutout


def use_mask(monkeypatch: pytest.MonkeyPatch, mask: np.ndarray) -> None:
    session = SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="input")],
        run=lambda _, inputs: [mask[None, None].astype(np.float32)],
    )
    monkeypatch.setattr(cutout, "get_session", lambda: session)


def photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (200, 400), "red").save(out, "JPEG")
    return out.getvalue()


def test_background_is_transparent_and_cropped(monkeypatch) -> None:
    mask = np.zeros((1024, 1024))
    mask[256:768, 256:768] = 1  # nửa giữa ảnh
    use_mask(monkeypatch, mask)

    result = Image.open(io.BytesIO(cutout.remove_background(photo())))

    assert (result.format, result.mode) == ("WEBP", "RGBA")
    assert result.width == pytest.approx(100, abs=6)
    assert result.height == pytest.approx(200, abs=6)
    assert result.getpixel((result.width // 2, result.height // 2))[3] == 255


@pytest.mark.parametrize("value", [0.0, 0.2, 1.0])
def test_flat_mask_means_nothing_found(monkeypatch, value) -> None:
    use_mask(monkeypatch, np.full((1024, 1024), value))
    with pytest.raises(cutout.NothingFound):
        cutout.remove_background(photo())


def test_faint_noise_is_not_an_item(monkeypatch) -> None:
    mask = np.zeros((1024, 1024))
    mask[100:200, 100:200] = 0.3
    use_mask(monkeypatch, mask)
    with pytest.raises(cutout.NothingFound):
        cutout.remove_background(photo())
