#!/usr/bin/env bash
# Tách nền mọi ảnh trong samples/private/ qua stack đang chạy, để tự xem chất lượng.
# Kết quả nằm ở samples/private/out/ (không vào git). Món đồ tạo ra để thử sẽ được xoá.
set -euo pipefail
cd "$(dirname "$0")/.."

api="http://$(docker compose port web 8080 | sed 's/0\.0\.0\.0/localhost/')/api"
mkdir -p samples/private/out
shopt -s nullglob nocaseglob
photos=(samples/private/*.{jpg,jpeg,png,webp,heic,heif})
if [ ${#photos[@]} -eq 0 ]; then
  echo "Chưa có ảnh nào trong samples/private/" >&2
  exit 1
fi

item=
trap '[ -z "$item" ] || curl -fsS -X DELETE "$api/items/$item"' EXIT
for photo in "${photos[@]}"; do
  name=$(basename "$photo")
  if ! created=$(curl -sS --fail-with-body --max-time 30 -F "image=@\"$photo\"" "$api/items"); then
    echo "LỖI  $name: $created"
    continue
  fi
  item=$(sed -E 's/.*"id":"([^"]+)".*/\1/' <<<"$created")
  result="LỖI  $name: chờ quá 60 giây"
  for _ in $(seq 120); do
    state=$(curl -fsS --max-time 15 "$api/items/$item")
    if grep -qF '"has_cutout":true' <<<"$state"; then
      curl -fsS --max-time 15 -o "samples/private/out/$name.webp" "$api/items/$item/cutout"
      result="OK   $name"
      break
    elif grep -qF '"status":"failed"' <<<"$state"; then
      result="LỖI  $name: $(sed -E 's/.*"error":"([^"]*)".*/\1/' <<<"$state")"
      break
    fi
    sleep 0.5
  done
  echo "$result"
  curl -fsS --max-time 15 -X DELETE "$api/items/$item"
  item=
done
echo "Xem kết quả: samples/private/out/"
