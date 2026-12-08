# job-posting-chatbot

취업준비생을 위한 AI 채용공고 상담 챗봇 (개인 비영리 프로젝트, 개발 중)

어느 웹사이트에나 `<script>` 한 줄로 붙는 상담 위젯입니다. 공고를 찾아 주고, 붙여 넣은 공고의 필수·우대 요건을 나눠 주고, 사기 공고 신호를 경고하고, 봇이 못 답하면 상담원에게 넘깁니다.

> 사람인 공식 서비스가 아닙니다. 공고 정보는 사람인 오픈 API에서 제공받습니다. Powered by [취업 사람인](http://www.saramin.co.kr)

## 왜 만드나

구직자 설문에서 가장 큰 불편은 연봉을 알 수 없는 것, 직무 설명이 모호한 것, 필수와 우대가 헷갈리는 것이었습니다. 이 챗봇은 공고 하나를 근거를 대며 정확히 읽어 주는 데 집중합니다. 공고에 없는 정보는 "없다"고 답하고 지어내지 않습니다.

## 구조

```
widget/embed.js  →  backend (Spring Boot, :8080)  →  ai-server (FastAPI, :8000)  →  사람인 API
 임베드 위젯          /api/chat · handoff · feedback     의도 분류·공고 분석·검색       (캐시·일일 한도)
```

| 폴더 | 내용 |
| --- | --- |
| `ai-server/` | 공고 검색(사람인 API, 키 없으면 샘플), 본문 필수·우대 분리, 사기 신호 탐지, 상담원 이관 판단 |
| `backend/` | 위젯용 API, AI 서버 장애 시 대체 응답, 상담원 이관 접수, 피드백 |
| `widget/` | 어느 사이트에나 붙는 채팅 위젯 (의존성 없음) |
| `demo/` | 위젯을 붙인 가상 채용 사이트 |
| `eval/` | 평가 질문 30문항과 실행기 (`python eval/run_eval.py`) |
| `ai-server/knowledge/` | 챗봇이 근거로 쓰는 안내 문서 (공고 읽는 법, 직무 설명, 사기 공고) |
| `docs/adr/` | 결정 기록 |

## 실행

```bash
# AI 서버 (키가 없으면 샘플 데이터로 동작)
cd ai-server && pip install -e ".[dev]" && uvicorn app.main:app --reload

# 백엔드
cd backend && mvn spring-boot:run

# 데모: demo/index.html 을 브라우저로 열기
```

또는 `docker compose up --build`.

| 환경 변수 | 설명 |
| --- | --- |
| `SARAMIN_ACCESS_KEY` | 사람인 API 키. 없으면 샘플 모드 |
| `CACHE_TTL_SECONDS` | 검색 결과 캐시 시간 (기본 21600) |
| `SARAMIN_DAILY_LIMIT` | 하루 호출 상한 (기본 450, API 한도 500) |
| `LLM_PROVIDER` | `none`(기본) · `ollama` · `anthropic` |
| `OLLAMA_MODEL` | 기본 `qwen3.5:4b` |
| `LLM_DAILY_LIMIT` | 하루 LLM 호출 상한 (기본 2000) |
| `LANGFUSE_PUBLIC_KEY` · `LANGFUSE_SECRET_KEY` · `LANGFUSE_HOST` | Langfuse 추적. 키가 없으면 추적만 꺼지고 일별 집계(`GET /stats/daily`)는 계속 동작 |
| `LLM_PRICE_IN_PER_M` · `LLM_PRICE_OUT_PER_M` | 비용 집계용 100만 토큰당 단가 USD (기본 0.10 · 0.50, Haiku 5.5 기준 ADR 0003) |
| `DB_URL` · `DB_USER` · `DB_PASSWORD` | 백엔드 DB (기본은 메모리 H2, compose는 PostgreSQL) |
| `HANDOFF_WEBHOOK_URL` | 상담원 연결 요청을 보낼 디스코드 웹훅 (없으면 로그만) |
| `ALERT_WEBHOOK_URL` | AI 서버·LLM·DB 장애/복구 알림 디스코드 웹훅 (없으면 `HANDOFF_WEBHOOK_URL`, 둘 다 없으면 로그만) |
| `HEALTH_CHECK_INTERVAL_MS` | 헬스체크 주기 (기본 60000) |
| `ADMIN_TOKEN` | 상담원 API(`/api/admin/**`) 토큰. 없으면 관리자 API 꺼짐 |
| `AI_SERVER_URL` | 백엔드가 부를 AI 서버 주소 |
| `WIDGET_ALLOWED_ORIGINS` | 위젯을 붙일 사이트 (CORS) |

## 상담원 응대

```bash
# 열린 요청 보기
curl -H "X-Admin-Token: $ADMIN_TOKEN" http://localhost:8080/api/admin/handoffs
# 답장 (위젯이 15초마다 확인해 사용자 창에 띄운다)
curl -X POST -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"reply":"확인해 보니 ..."}' http://localhost:8080/api/admin/handoffs/1/reply
# 열린 요청 수, 오답 신고 수
curl -H "X-Admin-Token: $ADMIN_TOKEN" http://localhost:8080/api/admin/stats
```

## 로드맵

- [x] MVP 뼈대: 검색·본문 분석·사기 신호·상담원 이관·피드백·임베드 위젯
- [ ] 사람인 API 키 연결
- [x] LlamaIndex 근거 검색(글자 2-gram BM25)과 LLM 답변, 평가 실행기 (WBS 3.3)
- [ ] Ollama·Haiku·Sonnet 실측 비교
- [x] 대화·이관·피드백 DB 저장, 상담원 디스코드 알림·답장, 위젯에서 답장 수신 (WBS 3.4)
- [ ] 카카오톡 채널, pgvector 하이브리드 검색
- [ ] Langfuse 추적·평가 대시보드 (WBS 3.6)
- [ ] 온톨로지, 파인튜닝 비교 (WBS 3.8~3.9)
