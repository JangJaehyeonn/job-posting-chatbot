"""FastAPI 진입점."""

from __future__ import annotations

from fastapi import FastAPI

from app.chat import handle
from app.config import load_settings
from app.models import ChatRequest, ChatResponse
from app.saramin import DailyQuota, JobSource, SampleClient, SaraminClient, TTLCache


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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "sample" if isinstance(_source, SampleClient) else "saramin"}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    return handle(req.message, _source)
