"""Đọc, ghi, xoá ảnh trong bucket."""

from botocore.exceptions import ClientError

from app.clients import get_s3
from app.config import get_settings


def put(key: str, data: bytes, content_type: str) -> None:
    get_s3().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type
    )


def get(key: str) -> bytes | None:
    try:
        return get_s3().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise


def delete(key: str) -> None:
    get_s3().delete_object(Bucket=get_settings().s3_bucket, Key=key)
