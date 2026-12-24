#!/usr/bin/env bash
# Kiểm tra phần theo dõi: test cảnh báo, Prometheus lấy được số liệu, câu hỏi nào trong dashboard cũng chạy được.
set -euo pipefail
cd "$(dirname "$0")/.."

compose() { docker compose --profile monitoring "$@"; }

compose exec -T -w /etc/prometheus prometheus promtool check config prometheus.yml
compose exec -T -w /etc/prometheus prometheus promtool test rules alerts_test.yml

python3 - "http://$(compose port prometheus 9090)" "http://$(compose port grafana 3000)" <<'PY'
import json
import sys
import time
import urllib.parse
import urllib.request

prometheus, grafana = sys.argv[1:]


def get(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def query(expr):
    return get(f"{prometheus}/api/v1/query?" + urllib.parse.urlencode({"query": expr}))["data"]["result"]


# Có số liệu thật từ cả hai bên, không chỉ là trang trả lời được.
NEEDED = ['up{job="api"} == 1', 'up{job="worker"} == 1', "ai_cost_usd_total", "ai_daily_limit",
          "app_dependency_up", "worker_task_duration_seconds_count"]
deadline = time.monotonic() + 60
while missing := [expr for expr in NEEDED if not query(expr)]:
    if time.monotonic() > deadline:
        sys.exit(f"LỖI: Prometheus chưa có: {missing}")
    time.sleep(2)
print("OK  prometheus")

dashboard = get(f"{grafana}/api/dashboards/uid/fashionista")["dashboard"]
exprs = [t["expr"] for panel in dashboard["panels"] for t in panel.get("targets", [])]
for expr in exprs:
    query(expr.replace("$__rate_interval", "1m").replace("$__interval", "1m"))
print(f"OK  grafana, {len(exprs)} câu hỏi")
PY
