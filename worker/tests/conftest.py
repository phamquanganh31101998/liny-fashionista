import os
import tempfile

# Phải đặt trước khi import app: config được đọc lúc import.
os.environ |= {
    "REDIS_URL": "redis://localhost:6379/15",
    "DATABASE_URL": "postgresql+psycopg://unused",
    "S3_ENDPOINT": "http://unused",
    "S3_BUCKET": "unused",
    "AI_PROVIDER": "mock",
    "PROMETHEUS_MULTIPROC_DIR": tempfile.mkdtemp(prefix="fashionista-test-metrics-"),
}
