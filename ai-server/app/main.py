"""FastAPI 진입점."""

from __future__ import annotations

from fastapi import FastAPI

from app.alio import AlioClient
from app.chat import ChatBot
from app.config import load_settings
from app.llm import Answerer, make_llm
from app.models import ChatRequest, ChatResponse
from app.saramin import DailyQuota, JobSource, MultiSource, SampleClient, SaraminClient, TTLCache
from app.tracing import Tracer, make_langfuse_sink


def build_source() -> JobSource:
    """키가 있는 출처만 묶는다. 사람인을 먼저, 공공기관 채용정보를 다음에 묻는다."""
    settings = load_settings()
    if settings.use_mock:
        return SampleClient()
    sources: list[JobSource] = []
    if settings.saramin_access_key:
        sources.append(
            SaraminClient(
                settings.saramin_access_key,
                TTLCache(settings.cache_ttl_seconds),
                DailyQuota(settings.daily_call_limit),
            )
        )
    if settings.data_go_kr_service_key:
        sources.append(
            AlioClient(
                settings.data_go_kr_service_key,
                TTLCache(settings.cache_ttl_seconds),
                DailyQuota(settings.alio_daily_limit, name="공공기관 채용정보 API"),
            )
        )
    return MultiSource(sources)


def source_mode(source: JobSource) -> str:
    """헬스 체크에 보여 줄 공고 출처 이름."""
    if isinstance(source, SampleClient):
        return "sample"
    if isinstance(source, MultiSource):
        names = {SaraminClient: "saramin", AlioClient: "alio"}
        return "+".join(names.get(type(s), type(s).__name__) for s in source.sources)
    return type(source).__name__


app = FastAPI(title="job-posting-chatbot AI server")
_source = build_source()
_tracer = Tracer(sink=make_langfuse_sink())
_bot = ChatBot(source=_source, answerer=Answerer(llm=make_llm(), tracer=_tracer))


@app.get("/health")
def health() -> dict[str, str | int]:
    return {
        "status": "ok",
        "mode": source_mode(_source),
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
