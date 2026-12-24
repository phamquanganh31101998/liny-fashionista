"""Tách nền ảnh bằng model IS-Net, chạy trên CPU.

Đây là model `isnet-general-use` của rembg, nhưng gọi thẳng onnxruntime: rembg kéo thêm
numba, scipy... làm image nặng hơn và tốn RAM hơn, trong khi phần cần dùng chỉ vài dòng.
"""

import io
from functools import lru_cache

import numpy as np
import onnxruntime as ort
from PIL import Image

from app.config import get_settings

INPUT_SIZE = (1024, 1024)  # cố định theo model
MIN_CONFIDENCE = 0.5
VISIBLE = 16  # alpha dưới mức này coi như nền, khi cắt viền thừa


class NothingFound(Exception):
    """Model không thấy vật nào nổi bật trong ảnh."""


@lru_cache
def get_session() -> ort.InferenceSession:
    """Nạp model ở lần dùng đầu, tức là trong process con: onnxruntime không chịu được fork."""
    settings = get_settings()
    options = ort.SessionOptions()
    options.intra_op_num_threads = settings.onnx_threads
    # Trả RAM lại sau mỗi ảnh, thay vì giữ suốt mức cao nhất. Không chậm hơn đáng kể.
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(settings.model_path, options, providers=["CPUExecutionProvider"])


def predict_mask(image: Image.Image) -> Image.Image:
    """Ảnh xám cùng kích thước: trắng là món đồ, đen là nền."""
    pixels = np.asarray(image.resize(INPUT_SIZE, Image.Resampling.LANCZOS), dtype=np.float32)
    pixels = pixels / max(pixels.max(), 1.0) - 0.5
    session = get_session()
    name = session.get_inputs()[0].name
    mask = session.run(None, {name: pixels.transpose(2, 0, 1)[None]})[0][0, 0]

    low, high = float(mask.min()), float(mask.max())
    # Kéo giãn ở dưới sẽ biến cả nhiễu thành "món đồ", nên phải kiểm tra trước.
    if high < MIN_CONFIDENCE or high - low < 0.1:
        raise NothingFound
    mask = (mask - low) / (high - low)
    return Image.fromarray((mask * 255).astype(np.uint8)).resize(
        image.size, Image.Resampling.LANCZOS
    )


def remove_background(data: bytes) -> bytes:
    """Trả về WebP nền trong suốt, đã cắt sát món đồ."""
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGB")
        profile = source.info.get("icc_profile")
    mask = predict_mask(image)
    box = mask.point(lambda alpha: 255 if alpha >= VISIBLE else 0).getbbox()
    if box is None:
        raise NothingFound
    image.putalpha(mask)

    out = io.BytesIO()
    image.crop(box).save(out, "WEBP", quality=85, icc_profile=profile)
    return out.getvalue()
