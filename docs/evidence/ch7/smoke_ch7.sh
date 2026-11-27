#!/usr/bin/env bash
# 第 7 章证据一键复现：登录 → 注册真实 wrfout → 打 6 个 WRF 端点
# 用法：SECURITY_USER_PASSWORD=xxx bash docs/evidence/ch7/smoke_ch7.sh
#       （可选）GW=http://host:8088  WRF_FILE=/data/wrfout_xxx
set -euo pipefail

GW=${GW:-http://127.0.0.1:8088}
USER_NAME=${USER_NAME:-admin}
PASS=${SECURITY_USER_PASSWORD:?请先设置 SECURITY_USER_PASSWORD}
WRF_FILE=${WRF_FILE:-/data/wrfout_d01_2026-09-15_00_00_00}

STAMP=$(date +%Y%m%d_%H%M%S)
OUT="$(cd "$(dirname "$0")" && pwd)/run_${STAMP}"
mkdir -p "$OUT"
echo "== evidence dir: $OUT"

TOKEN=$(curl -sf -X POST "$GW/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"${USER_NAME}\",\"password\":\"${PASS}\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
echo "== login ok, token ${#TOKEN} chars"

SIZE=$(stat -c %s "$WRF_FILE" 2>/dev/null || echo 0)
REG=$(curl -sf -X POST "$GW/api/wrf/upload" \
  -H "Authorization: Bearer ${TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"fileName\":\"$(basename "$WRF_FILE")\",\"filePath\":\"${WRF_FILE}\",\"fileSize\":${SIZE}}")
echo "$REG" > "$OUT/register.json"
echo "== register: $REG"
FILE_ID=$(echo "$REG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["fileId"])')
echo "$FILE_ID" > "$OUT/fileId.txt"

for ep in stats data height-layers turbulence visibility lightning-risk; do
  case "$ep" in
    stats) URL="$GW/api/wrf/stats?fileId=$FILE_ID" ;;
    data)  URL="$GW/api/wrf/data?fileId=$FILE_ID" ;;
    *)     URL="$GW/api/wrf/$ep?fileId=$FILE_ID&height=100" ;;
  esac
  CODE=$(curl -s -o "$OUT/$ep.json" -w '%{http_code}' \
    -H "Authorization: Bearer ${TOKEN}" "$URL")
  echo "== $ep -> HTTP $CODE ($(wc -c < "$OUT/$ep.json") B)"
done

echo "== done. 证据在 $OUT"
