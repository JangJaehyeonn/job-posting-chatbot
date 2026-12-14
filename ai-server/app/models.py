"""공고·응답 데이터 모델."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Posting(BaseModel):
    """공고 검색 결과 한 건. 사람인은 본문을 주지 않고, 공공기관 채용정보는 응시자격·우대 본문을 준다."""

    id: str
    title: str
    company: str
    url: str
    location: str = ""
    job_type: str = ""
    experience: str = ""
    education: str = ""
    salary: str = ""
    keywords: list[str] = Field(default_factory=list)
    expires_at: str = ""
    active: bool = True
    sample: bool = False
    provider: str = "saramin"
    qualifications: str = ""
    preferred: str = ""


class PostingSections(BaseModel):
    """사용자가 붙여 넣은 공고 본문을 나눈 결과."""

    duties: list[str] = Field(default_factory=list)
    required: list[str] = Field(default_factory=list)
    preferred: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    salary_mentioned: bool = False


class RiskSignal(BaseModel):
    """사기·허위 공고 위험 신호."""

    kind: str
    evidence: str


class Source(BaseModel):
    title: str
    url: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    session_id: str = Field(default="anonymous", max_length=100)


class ChatResponse(BaseModel):
    answer: str
    intent: str
    sources: list[Source] = Field(default_factory=list)
    risks: list[RiskSignal] = Field(default_factory=list)
    handoff_suggested: bool = False
    # 이 답변에 실제로 쓴 공고 출처. 공고를 쓰지 않은 답변(지식·분석·샘플)은 비워 둔다.
    attribution: str = ""
