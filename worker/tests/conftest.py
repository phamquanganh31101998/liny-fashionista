import os

# Phải đặt trước khi import app: config được đọc lúc import.
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
