"""질문별 추적(Langfuse)과 일별 비용·응답 시간·LLM 실패 집계.

- 집계(`DailyStats`)는 프로세스 안에서 항상 켜져 있고 `/stats/daily`로 볼 수 있다.
- Langfuse는 `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`가 있을 때만 켜진다. 키는 환경 변수로만 받는다.
- 추적 실패는 답변을 막지 않는다. 다만 실패 건수는 `trace_errors`로 세고 로그에 남긴다.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

log = logging.getLogger(__name__)


def prompt_version(prompt: str) -> str:
    """프롬프트 본문의 해시 앞 8자리. 프롬프트를 고치면 버전이 자동으로 바뀐다."""
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8]


@dataclass(frozen=True)
class LLMCall:
    """LLM 호출 1건의 기록."""

    question: str
    contexts: list[str]
    prompt: str
    prompt_version: str
    model: str
    response: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    ok: bool
    fallback_reason: str = ""  # "", "error", "empty", "quota"


def extract_usage(raw: Any) -> tuple[int, int]:
    """공급자별 응답에서 (입력 토큰, 출력 토큰)을 찾는다. 없으면 (0, 0)."""
    if raw is None:
        return 0, 0
    if isinstance(raw, dict):
        usage = raw.get("usage")
        if isinstance(usage, dict):
            return int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        return int(raw.get("prompt_eval_count") or 0), int(raw.get("eval_count") or 0)
    usage = getattr(raw, "usage", None)
    if usage is not None:
        return int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)
    return 0, 0


@dataclass
class _Day:
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)


def _percentile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, int(round(q * (len(sorted_values) - 1))))
    return sorted_values[idx]


class DailyStats:
    """날짜별 호출 수·실패 수·토큰·비용·응답 시간."""

    def __init__(self, price_in_per_m: float, price_out_per_m: float, today: Callable[[], date] = date.today) -> None:
        self.price_in_per_m = price_in_per_m
        self.price_out_per_m = price_out_per_m
        self._today = today
        self._days: dict[str, _Day] = {}

    def add(self, call: LLMCall) -> None:
        day = self._days.setdefault(self._today().isoformat(), _Day())
        day.calls += 1
        if not call.ok:
            day.failures += 1
        day.input_tokens += call.input_tokens
        day.output_tokens += call.output_tokens
        day.cost_usd += (call.input_tokens * self.price_in_per_m + call.output_tokens * self.price_out_per_m) / 1_000_000
        day.latencies_ms.append(call.latency_ms)

    def summary(self) -> list[dict[str, Any]]:
        """날짜 오름차순 요약."""
        rows: list[dict[str, Any]] = []
        for key in sorted(self._days):
            d = self._days[key]
            lat = sorted(d.latencies_ms)
            rows.append(
                {
                    "date": key,
                    "calls": d.calls,
                    "failures": d.failures,
                    "input_tokens": d.input_tokens,
                    "output_tokens": d.output_tokens,
                    "cost_usd": round(d.cost_usd, 6),
                    "latency_ms_avg": round(sum(lat) / len(lat), 1) if lat else 0.0,
                    "latency_ms_p95": round(_percentile(lat, 0.95), 1),
                }
            )
        return rows


class Sink(Protocol):
    def emit(self, call: LLMCall) -> None: ...


class LangfuseSink:
    """Langfuse에 질문 1건을 추적 1개로 보낸다 (근거·프롬프트·응답·토큰·프롬프트 버전)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def emit(self, call: LLMCall) -> None:
        with self.client.start_as_current_observation(
            name="answer",
            as_type="generation",
            input={"question": call.question, "contexts": call.contexts, "prompt": call.prompt},
            model=call.model,
            version=call.prompt_version,
            metadata={"prompt_version": call.prompt_version, "latency_ms": call.latency_ms, "fallback_reason": call.fallback_reason},
            level="DEFAULT" if call.ok else "WARNING",
            status_message=call.fallback_reason or None,
        ) as gen:
            gen.update(output=call.response, usage_details={"input": call.input_tokens, "output": call.output_tokens})

    def flush(self) -> None:
        self.client.flush()


def make_langfuse_sink() -> LangfuseSink | None:
    """Langfuse 키가 환경 변수에 있을 때만 켠다."""
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        return None
    from langfuse import Langfuse  # 선택 의존성: 키가 없으면 불러오지 않는다

    return LangfuseSink(Langfuse())


@dataclass
class Tracer:
    """호출 기록을 집계에 더하고, 켜져 있으면 Langfuse로도 보낸다."""

    stats: DailyStats = field(
        default_factory=lambda: DailyStats(
            float(os.environ.get("LLM_PRICE_IN_PER_M", "0.10")),
            float(os.environ.get("LLM_PRICE_OUT_PER_M", "0.50")),
        )
    )
    sink: Sink | None = None
    trace_errors: int = 0

    def record(self, call: LLMCall) -> None:
        self.stats.add(call)
        if self.sink is None:
            return
        try:
            self.sink.emit(call)
        except Exception as exc:  # noqa: BLE001 - 추적 장애가 답변을 막으면 안 된다
            self.trace_errors += 1
            log.warning("Langfuse trace failed (%d so far): %s", self.trace_errors, exc)
