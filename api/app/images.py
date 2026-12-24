"""Chuẩn hoá ảnh người dùng gửi lên, trước khi lưu."""

import io

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()

FORMATS = ["JPEG", "PNG", "WEBP", "HEIF"]  # ảnh iPhone thường là HEIC, thuộc nhóm HEIF
MAX_PIXELS = 50_000_000  # đủ cho ảnh 48MP; chặn file nhỏ nhưng bung ra rất lớn
MAX_SIDE = 2048


class UnsupportedImage(Exception):
    """Không phải ảnh đọc được, sai định dạng hoặc quá nhiều điểm ảnh."""


def normalize(data: bytes) -> bytes:
    """Trả về JPEG đã xoay đúng chiều, thu nhỏ, và không còn EXIF (trong đó có toạ độ GPS)."""
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise UnsupportedImage("Ảnh quá lớn, tối đa 50 megapixel")
            # Thu nhỏ trước khi xoay để đỡ tốn RAM.
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            upright = ImageOps.exif_transpose(image)
            # Hồ sơ màu không chứa thông tin riêng tư, bỏ đi thì ảnh iPhone bị nhạt màu.
            profile = image.info.get("icc_profile") if upright.mode in ("RGB", "RGBA") else None
            if upright.has_transparency_data:
                # JPEG không có nền trong suốt: đặt lên nền trắng, nếu không sẽ thành đen.
                rgba = upright.convert("RGBA")
                flat = Image.new("RGB", rgba.size, "white")
                flat.paste(rgba, mask=rgba.getchannel("A"))
            else:
                flat = upright.convert("RGB")
    except UnidentifiedImageError as exc:
        raise UnsupportedImage("Chỉ nhận ảnh JPEG, PNG, WebP hoặc HEIC") from exc
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UnsupportedImage("Ảnh bị hỏng, không đọc được") from exc

    out = io.BytesIO()
    flat.info.clear()
    flat.save(out, "JPEG", quality=90, icc_profile=profile)
    return out.getvalue()
