"""FastAPI 진입점."""

from __future__ import annotations

from fastapi import FastAPI

from app.chat import ChatBot
from app.config import load_settings
from app.llm import Answerer, make_llm
from app.models import ChatRequest, ChatResponse
from app.saramin import DailyQuota, JobSource, SampleClient, SaraminClient, TTLCache
from app.tracing import Tracer, make_langfuse_sink


def build_source() -> JobSource:
    settings = load_settings()
    if settings.use_mock:
        return SampleClient()
    assert settings.saramin_access_key is not None
    return SaraminClient(
        settings.saramin_access_key,
        TTLCache(settings.cache_ttl_seconds),
        DailyQuota(settings.daily_call_limit),
    )


app = FastAPI(title="job-posting-chatbot AI server")
_source = build_source()
_tracer = Tracer(sink=make_langfuse_sink())
_bot = ChatBot(source=_source, answerer=Answerer(llm=make_llm(), tracer=_tracer))


@app.get("/health")
def health() -> dict[str, str | int]:
    return {
        "status": "ok",
        "mode": "sample" if isinstance(_source, SampleClient) else "saramin",
        "llm": _bot.answerer.mode,
        "llm_failures": _bot.answerer.failures,
    }


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    return _bot.handle(req.message)


@app.get("/stats/daily")
def daily_stats() -> dict[str, object]:
    """일별 LLM 호출 수·실패·토큰·비용·응답 시간 (프로세스 시작 이후)."""
    return {"days": _tracer.stats.summary(), "trace_errors": _tracer.trace_errors}
