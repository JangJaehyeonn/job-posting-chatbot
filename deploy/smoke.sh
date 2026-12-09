#!/usr/bin/env bash
# 배포 스모크 테스트: 챗봇 API가 AI 서버까지 거쳐 답하고, 위젯·데모가 열리고, 관리자 API가 밖에서 막혔는지 본다.
#   BASE=https://chat.example.com deploy/smoke.sh
set -euo pipefail
BASE="${BASE:-http://localhost:8080}"
CURL=(curl -sS --fail --max-time 30 ${CURL_INSECURE:+-k})

for i in $(seq 1 60); do
  if "${CURL[@]}" -o /dev/null -X POST "$BASE/api/chat" -H 'Content-Type: application/json' -d '{"message":"ping","sessionId":"smoke"}' 2>/dev/null; then break; fi
  [ "$i" = 60 ] && { echo "백엔드가 응답하지 않음: $BASE" >&2; exit 1; }
  sleep 3
done

resp=$("${CURL[@]}" -X POST "$BASE/api/chat" -H 'Content-Type: application/json' -d '{"message":"백엔드 신입 공고 찾아줘","sessionId":"smoke"}')
echo "$resp" | python3 -c '
import json, sys
r = json.load(sys.stdin)
assert r.get("intent") not in (None, "error"), f"AI 서버를 거치지 못함: {r}"
assert r.get("answer"), f"빈 답변: {r}"
print("chat ok:", r["intent"])
'

if [ "${CHECK_STATIC:-0}" = 1 ]; then
  "${CURL[@]}" -o /dev/null "$BASE/widget/embed.js" && echo "widget ok"
  "${CURL[@]}" "$BASE/demo/" | grep -q 'embed.js' && echo "demo ok"
  code=$(curl -sS -o /dev/null -w '%{http_code}' ${CURL_INSECURE:+-k} "$BASE/api/admin/stats")
  [ "$code" = 404 ] || { echo "관리자 API가 밖에서 열려 있음 ($code)" >&2; exit 1; }
  echo "admin blocked ok"
fi
echo "smoke passed: $BASE"
