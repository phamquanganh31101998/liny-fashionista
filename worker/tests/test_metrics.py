import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from prometheus_client import CollectorRegistry
from prometheus_client.multiprocess import MultiProcessCollector

from app import metrics


@pytest.fixture
def value():
    def read(name: str, **labels: str) -> float | None:
        registry = CollectorRegistry()
        MultiProcessCollector(registry)
        return registry.get_sample_value(name, labels)

    return read


def test_every_task_starts_from_zero(value) -> None:
    metrics.start_from_zero()
    labels = {"task": "suggest_outfits", "state": "FAILURE"}
    assert value("worker_task_duration_seconds_count", **labels) == 0


def test_a_finished_task_is_counted_once(value) -> None:
    task = SimpleNamespace(name="demo")
    metrics.task_started("1")
    metrics.task_finished("1", task, "RETRY")
    metrics.task_finished("1", task, "RETRY")  # không có lần bắt đầu thì bỏ qua
    assert value("worker_task_duration_seconds_count", task="demo", state="RETRY") == 1
    assert metrics.started == {}


def test_import_writes_nothing(tmp_path) -> None:
    """`celery inspect` và `make reclassify` cũng import app, lúc thư mục có thể chưa có."""
    folder = tmp_path / "metrics"
    env = os.environ | {"PROMETHEUS_MULTIPROC_DIR": str(folder)}
    subprocess.run([sys.executable, "-c", "import app.tasks"], env=env, check=True)
    assert not folder.exists()
