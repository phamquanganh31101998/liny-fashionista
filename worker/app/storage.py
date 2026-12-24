"""Đọc, ghi, xoá ảnh trong bucket."""

from functools import lru_cache

import boto3
from botocore.client import BaseClient
from botocore.config import Config

from app.config import get_settings


@lru_cache
def get_s3() -> BaseClient:
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        config=Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 2},
            s3={"addressing_style": "path"},
        ),
    )


def get(key: str) -> bytes:
    return get_s3().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()


def put(key: str, data: bytes, content_type: str) -> None:
    get_s3().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type
    )


def delete(key: str) -> None:
    get_s3().delete_object(Bucket=get_settings().s3_bucket, Key=key)
