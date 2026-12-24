#!/usr/bin/env bash
# Kiểm tra stack đang chạy: trang web, API (Postgres, Redis, storage) và đường đi Redis → worker.
set -euo pipefail
cd "$(dirname "$0")/.."

web="http://$(docker compose port web 8080 | sed 's/0\.0\.0\.0/localhost/')"

grep -q '<div id="root">' <<<"$(curl -fsS --max-time 10 "$web/")"
echo "OK  web"

curl -fsS --max-time 15 "$web/api/readyz"
echo; echo "OK  api"

id=$(docker compose exec -T worker celery -A app.celery_app call ping | tail -1 | tr -d '\r')
for _ in $(seq 20); do
  if grep -qF "ping[$id]: pong" <<<"$(docker compose logs --no-color worker)"; then
    echo "OK  worker"
    exit 0
  fi
  sleep 1
done
echo "LỖI: worker không xử lý job ping $id sau 20 giây" >&2
exit 1
