# 0003. 질문별 추적은 Langfuse, 일별 집계는 AI 서버 안에서

- 상태: 확정
- 날짜: 2026-12-08

## 결정

- LLM 호출마다 질문·검색 근거·프롬프트·응답·토큰·응답 시간·프롬프트 버전을 Langfuse에 추적 1건으로 보낸다. `langfuse`는 선택 의존성(`pip install ".[langfuse]"`)이고 `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`가 있을 때만 켠다. 키는 환경 변수로만 받는다.
- 프롬프트 버전은 `SYSTEM_PROMPT`의 SHA-256 앞 8자리다. 프롬프트를 고치면 버전이 자동으로 바뀌어 사람이 올리는 것을 잊을 수 없다.
- 일별 호출·실패·토큰·비용·응답 시간(평균, p95)은 Langfuse 없이도 `Tracer`가 메모리에 집계하고 `GET /stats/daily`로 보여 준다. Langfuse를 켜면 같은 값을 Langfuse 대시보드에서도 볼 수 있다.
- 비용은 토큰 × 단가(`LLM_PRICE_IN_PER_M`, `LLM_PRICE_OUT_PER_M`, 기본 0.10/0.50 USD, ADR 0002의 Haiku 5.5 추정과 같다)로 계산한다. Ollama는 단가를 0으로 둔다.

## 이유

- 키 없는 환경(CI, 평가)에서도 같은 코드 경로가 돌아야 한다. 추적을 선택 사항으로 두면 테스트가 외부 서비스에 의존하지 않는다.
- 집계가 프로세스 메모리라 재시작하면 사라진다. 장기 기록은 Langfuse가 맡는다.

## 안전장치

- 추적 전송이 실패해도 답변은 막지 않지만, 실패는 `trace_errors`와 로그에 남긴다.
- 프롬프트와 질문이 Langfuse로 나가므로, 자체 호스팅(`LANGFUSE_HOST`)을 쓸 수 있다. 사용자가 붙여 넣은 이력이 포함될 수 있다는 점은 운영 전에 확인한다.
