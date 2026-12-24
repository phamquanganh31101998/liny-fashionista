#!/usr/bin/env bash
# Kiểm tra stack đang chạy: trang web, API (Postgres, Redis, storage), upload và đường đi Redis → worker.
set -euo pipefail
cd "$(dirname "$0")/.."

web="http://$(docker compose port web 8080 | sed 's/0\.0\.0\.0/localhost/')"

grep -q '<div id="root">' <<<"$(curl -fsS --max-time 10 "$web/")"
echo "OK  web"

curl -fsS --max-time 15 "$web/api/readyz"
echo; echo "OK  api"

# Upload một ảnh PNG 1x1 rồi xoá: đi qua nginx, API, Postgres, storage và Redis thật.
png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
created=$(base64 -d <<<"$png" | curl -fsS --max-time 15 -F 'image=@-;filename=smoke.png' "$web/api/items")
item=$(sed -E 's/.*"id":"([^"]+)".*/\1/' <<<"$created")
curl -fsS --max-time 15 -o /dev/null "$web/api/items/$item/image"
curl -fsS --max-time 15 -X DELETE "$web/api/items/$item"
echo "OK  upload"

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
