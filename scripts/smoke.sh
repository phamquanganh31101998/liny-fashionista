#!/usr/bin/env bash
# Kiểm tra stack đang chạy: trang web, API (Postgres, Redis, storage), và một ảnh đi hết đường tách nền, phân loại.
set -euo pipefail
cd "$(dirname "$0")/.."

web="http://$(docker compose port web 8080 | sed 's/0\.0\.0\.0/localhost/')"

grep -q '<div id="root">' <<<"$(curl -fsS --max-time 10 "$web/")"
# Thiếu file thì nginx trả index.html với mã 200, nên phải xem nội dung.
grep -q '"display": "standalone"' <<<"$(curl -fsS --max-time 10 "$web/manifest.json")"
echo "OK  web"

curl -fsS --max-time 15 "$web/api/readyz"
echo; echo "OK  api"

# Ảnh áo đỏ vẽ sẵn, đi hết đường thật: nginx → API → storage, Redis → worker → model → storage.
created=$(docker compose exec -T worker python -c '
import sys
from PIL import Image, ImageDraw
image = Image.new("RGB", (600, 800), (190, 170, 140))
ImageDraw.Draw(image).polygon(
    [(200, 200), (400, 200), (520, 330), (440, 390), (410, 350), (410, 640),
     (190, 640), (190, 350), (160, 390), (80, 330)], fill=(170, 30, 40))
image.save(sys.stdout.buffer, "PNG")' | curl -fsS --max-time 15 -F 'image=@-;filename=smoke.png' "$web/api/items")
item=$(sed -E 's/.*"id":"([^"]+)".*/\1/' <<<"$created")
trap 'curl -fsS --max-time 15 -X DELETE "$web/api/items/$item"' EXIT
curl -fsS --max-time 15 -o /dev/null "$web/api/items/$item/image"
echo "OK  upload"

for _ in $(seq 60); do
  state=$(curl -fsS --max-time 15 "$web/api/items/$item")
  if grep -qF '"status":"ready"' <<<"$state"; then
    curl -fsS --max-time 15 -o /dev/null "$web/api/items/$item/cutout"
    echo "OK  worker"
    exit 0
  fi
  if grep -qF '"status":"failed"' <<<"$state"; then break; fi
  sleep 1
done
echo "LỖI: worker không xử lý được ảnh: $state" >&2
exit 1
