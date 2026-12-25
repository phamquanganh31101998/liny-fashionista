#!/usr/bin/env bash
# Kiểm tra stack đang chạy: trang web, API (Postgres, Redis, storage), đăng nhập, một ảnh đi hết đường tách nền, phân loại, rồi một lần gợi ý.
# Dùng một tài khoản tạm, xong thì xoá.
set -euo pipefail
cd "$(dirname "$0")/.."

web="http://$(docker compose port web 8080 | sed 's/0\.0\.0\.0/localhost/')"

grep -q '<div id="root">' <<<"$(curl -fsS --max-time 10 "$web/")"
# Thiếu file thì nginx trả index.html với mã 200, nên phải xem nội dung.
grep -q '"display": "standalone"' <<<"$(curl -fsS --max-time 10 "$web/manifest.json")"
echo "OK  web"

curl -fsS --max-time 15 "$web/api/readyz"
echo; echo "OK  api"

# Chưa đăng nhập thì không xem được gì.
code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "$web/api/items")
if [ "$code" != 401 ]; then echo "LỖI: chưa đăng nhập mà /items trả $code" >&2; exit 1; fi

user="smoke-$RANDOM$RANDOM" password=$(openssl rand -hex 16) jar=$(mktemp) item='' suggestion='' category=''
# shellcheck disable=SC2317,SC2329 # được gọi qua trap
cleanup() {
  if [ -n "$suggestion" ]; then api -X DELETE "$web/api/suggestions/$suggestion" || true; fi
  if [ -n "$category" ]; then api -X DELETE "$web/api/categories/$category" || true; fi
  if [ -n "$item" ]; then api -X DELETE "$web/api/items/$item" || true; fi
  docker compose exec -T api python -m app.users remove "$user" || true
  rm -f "$jar"
}
api() { curl -fsS --max-time 15 -b "$jar" "$@"; }
trap cleanup EXIT
docker compose exec -T api python -m app.users set "$user" <<<"$password" >/dev/null
api -c "$jar" --json @- "$web/api/auth/login" <<<"{\"username\":\"$user\",\"password\":\"$password\"}"
echo "OK  login"

# Nội dung sai thì API từ chối, nên không tạo góp ý rác trên Trello thật.
code=$(curl -sS --max-time 10 -b "$jar" -o /dev/null -w '%{http_code}' --json '{"kind":"bug","message":" "}' "$web/api/feedback")
if [ "$code" != 422 ]; then echo "LỖI: góp ý rỗng mà /feedback trả $code" >&2; exit 1; fi
echo "OK  feedback"

# Ảnh áo đỏ vẽ sẵn, đi hết đường thật: nginx → API → storage, Redis → worker → model → storage.
created=$(docker compose exec -T worker python -c '
import sys
from PIL import Image, ImageDraw
image = Image.new("RGB", (600, 800), (190, 170, 140))
ImageDraw.Draw(image).polygon(
    [(200, 200), (400, 200), (520, 330), (440, 390), (410, 350), (410, 640),
     (190, 640), (190, 350), (160, 390), (80, 330)], fill=(170, 30, 40))
image.save(sys.stdout.buffer, "PNG")' | api -F 'image=@-;filename=smoke.png' "$web/api/items")
item=$(sed -E 's/.*"id":"([^"]+)".*/\1/' <<<"$created")
api -o /dev/null "$web/api/items/$item/image"
echo "OK  upload"

wait_ready() { # wait_ready <đường dẫn>
  local state
  for _ in $(seq 60); do
    state=$(api "$web/api/$1")
    if grep -qF '"status":"ready"' <<<"$state"; then return; fi
    if grep -qF '"status":"failed"' <<<"$state"; then break; fi
    sleep 1
  done
  echo "LỖI: worker không làm xong $1: $state" >&2
  exit 1
}
wait_ready "items/$item"
api -o /dev/null "$web/api/items/$item/cutout"
echo "OK  worker"

# Xếp vào một loại tạm dùng như váy liền, để một món là đủ một bộ. Thời tiết có thể thiếu, vẫn phải gợi ý được.
created=$(api --json "{\"name\":\"$user\",\"kind\":\"dress\",\"add_item_ids\":[\"$item\"]}" "$web/api/categories")
category=$(sed -E 's/^\{"id":"([^"]+)".*/\1/' <<<"$created")
echo "OK  category"
created=$(api --json '{"wish":"smoke"}' "$web/api/suggestions")
suggestion=$(sed -E 's/^\{"id":"([^"]+)".*/\1/' <<<"$created")
wait_ready suggestions/latest
echo "OK  suggestion"

# Tranh thật tốn tiền nên chỉ thử với mock.
if [ "$(docker compose exec -T worker printenv AI_PROVIDER)" = mock ]; then
  api --json "{\"item_ids\":[\"$item\"]}" "$web/api/illustrations"
  for _ in $(seq 60); do
    latest=$(api "$web/api/suggestions/latest")
    drawing=$(sed -nE 's/.*"illustration":\{"id":"([^"]+)","status":"ready".*/\1/p' <<<"$latest")
    if [ -n "$drawing" ]; then break; fi
    sleep 1
  done
  if [ -z "$drawing" ]; then echo "LỖI: worker không vẽ xong: $latest" >&2; exit 1; fi
  api -o /dev/null "$web/api/illustrations/$drawing/image"
  echo "OK  illustration"
fi

# Đánh dấu rồi bỏ đánh dấu, để không để lại gì trong lịch sử mặc và gu.
mark() { api -X PUT --json "{\"item_ids\":[\"$item\"],\"$2\":$3}" "$web/api/outfits/$1"; }
mark worn worn true
mark rating liked true
latest=$(api "$web/api/suggestions/latest")
mark worn worn false
mark rating liked null
if ! grep -qF '"worn":true,"liked":true' <<<"$latest"; then
  echo "LỖI: không lưu được đã mặc và thích: $latest" >&2
  exit 1
fi
echo "OK  worn, liked"
