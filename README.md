# job-posting-chatbot

취업준비생을 위한 AI 채용공고 상담 챗봇 (개인 비영리 프로젝트, 개발 중)

어느 웹사이트에나 `<script>` 한 줄로 붙는 상담 위젯입니다. 공고를 찾아 주고, 붙여 넣은 공고의 필수·우대 요건을 나눠 주고, 사기 공고 신호를 경고하고, 봇이 못 답하면 상담원에게 넘깁니다.

> 채용 사이트의 공식 서비스가 아닙니다. 공고 검색은 공공데이터포털 [공공기관 채용정보 조회서비스](https://www.data.go.kr/)(재정경제부)를 씁니다. 사람인 오픈 API 연동 코드도 있지만 이용 승인을 받지 못해 꺼 두었습니다(키를 넣으면 켜지며, 그때는 "Powered by 취업 사람인"을 표기합니다).

## 한눈에 보기

| 항목 | 결과 | 근거 |
| --- | --- | --- |
| 챗봇 평가 (Claude Haiku 5.5, 50문항) | 의도 정확도 1.0 · 근거 hit@1 1.0 · 지어낸 연봉·날짜·결정 대행 0건 · 근거 모순 0건 | [`eval/REPORT.md`](eval/REPORT.md) |
| 운영 모델 선택 | Haiku 5.5: Sonnet 5.5와 정확도 같음(14/14), 1.4초, 약 20배 저렴. 로컬 qwen3.5:4b는 10/14 | [ADR 0002](docs/adr/0002-llm-provider.md) |
| 공고 요건 추출 (사람이 쓴 어려운 공고 57건, F1) | 규칙 파서 0.52 → **Haiku 0.93** → 1.5B LoRA 0.91 | [학습 곡선](eval/finetune/learning_curve.md) |
| LoRA 학습 데이터 | Haiku로 1,594건 생성(비용 $0.74), Sonnet 표본 검수 통과율 98.8% | [ADR 0005](docs/adr/0005-generated-training-data.md) |
| 배포 | `docker compose` 한 번 + Caddy 자동 HTTPS. CI가 매 PR마다 운영 구성을 실제로 띄워 확인 | [`deploy/`](deploy/README.md) |

## 왜 만드나

구직자 설문에서 가장 큰 불편은 연봉을 알 수 없는 것, 직무 설명이 모호한 것, 필수와 우대가 헷갈리는 것이었습니다. 이 챗봇은 공고 하나를 근거를 대며 정확히 읽어 주는 데 집중합니다. 공고에 없는 정보는 "없다"고 답하고 지어내지 않습니다.

## 구조

```mermaid
flowchart LR
  W["임베드 위젯<br/>widget/embed.js"] -->|/api/chat| B["백엔드<br/>Spring Boot"]
  B -->|대화·이관·피드백| DB[(PostgreSQL)]
  B -->|상담 요청·장애 알림| D[디스코드 웹훅]
  B --> A["AI 서버<br/>FastAPI + LlamaIndex"]
  A --> R{의도 분류}
  R -->|공고 검색| S["공공기관 채용정보 API<br/>(사람인 API는 키가 있을 때만)<br/>캐시 6h · 일일 한도"]
  R -->|붙여 넣은 공고| P["규칙 파서 → 못 읽으면 LLM 추출<br/>경험 대조는 코드로 판정"]
  R -->|사기 신호| K["위험 신호 규칙"]
  R -->|안내 질문| G["2-gram BM25 근거 검색 → Haiku 답변"]
```

| 폴더 | 내용 |
| --- | --- |
| `ai-server/` | 의도 분류, 공고 검색(공공기관 채용정보 API·사람인 API, 키가 없으면 샘플), 본문 필수·우대 분리, 사기 신호 탐지, 근거 검색·LLM 답변 |
| `backend/` | 위젯용 API, AI 서버 장애 시 대체 응답, 상담원 이관·답장, 피드백, 헬스 모니터 |
| `widget/` | 어느 사이트에나 붙는 채팅 위젯 (의존성 없음) |
| `demo/` | 위젯을 붙인 가상 채용 사이트 |
| `eval/` | 평가 50문항, 자동 채점(규칙 + LLM 모순 판정), 요건 추출 평가, LoRA 학습 |
| `deploy/` | 운영 compose, Caddyfile, 스모크 테스트 |
| `docs/adr/` | 결정 기록 |

## 설계에서 지킨 것

- **지어내지 않기:** 공고에 없는 연봉 금액·합격 일정은 답하지 않고, 지원 여부를 대신 결정하지 않습니다. 이 규칙은 `eval/scoring.py`가 매 평가마다 위반으로 셉니다.
- **판정은 코드로, 설명만 LLM으로:** 내 경험과 공고 요건 대조는 LLM에 맡겼을 때 로컬 모델이 틀려서, 충족/부족 판정을 코드로 옮기고 LLM은 결과를 풀어 쓰기만 합니다.
- **조용한 장애 전환 금지:** LLM이 실패하면 근거 문장 답변으로 넘어가되, 실패 건수를 로그와 평가 요약에 남기고 평가를 실패로 처리합니다.
- **비용 상한:** 하루 LLM 호출 상한(`LLM_DAILY_LIMIT`), 공고 API 일일 상한(공공기관 900건·사람인 450건)과 6시간 캐시.
- **크롤링 없음:** 공고는 공식 API와 사용자가 붙여 넣은 본문만 씁니다 ([ADR 0001](docs/adr/0001-job-data-source.md)).

## 실행

```bash
# AI 서버 (키가 없으면 샘플 데이터로 동작)
cd ai-server && pip install -e ".[dev]" && uvicorn app.main:app --reload

# 백엔드
cd backend && mvn spring-boot:run

# 데모: demo/index.html 을 브라우저로 열기
```

또는 `docker compose up --build`. 서버 배포는 [`deploy/README.md`](deploy/README.md).

| 환경 변수 | 설명 |
| --- | --- |
| `SARAMIN_ACCESS_KEY` | 사람인 API 키 (선택, 이용 승인 필요) |
| `DATA_GO_KR_SERVICE_KEY` | 공공데이터포털 공공기관 채용정보 키. 두 키가 모두 없으면 샘플 모드 |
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

- [x] MVP: 검색·본문 분석·사기 신호·상담원 이관·피드백·임베드 위젯
- [x] LlamaIndex 근거 검색(글자 2-gram BM25)과 LLM 답변, 평가 실행기
- [x] Ollama·Haiku·Sonnet 실측 비교 → 운영 Haiku 5.5
- [x] 대화·이관·피드백 DB 저장, 디스코드 알림·답장, 장애 알림
- [x] Langfuse 추적, 자동 채점(규칙 + LLM 모순 판정)
- [x] 요건 추출 LoRA 학습 곡선 (41 → 1,594건)
- [x] 배포 구성 (compose + Caddy, CI 기동 확인)
- [x] 공공기관 채용정보 API 연결 (사람인 API는 승인을 받지 못해 보류, 연동 코드는 유지)
- [ ] 실공고 50개로 요건 추출 평가
- [ ] 서버 배포, 카카오톡 채널
- [ ] 온톨로지(회사-공고-직무-기술-지역)와 일반 RAG 비교
