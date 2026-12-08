from __future__ import annotations

from app.chat import ChatBot
from app.matcher import extract_skills, match
from app.saramin import SampleClient

POSTING = """주요업무
- 사내 문서 기반 RAG 챗봇 개발

자격요건
- Python 또는 Java 개발 경험
- REST API 설계 경험

우대사항
- LlamaIndex, LangGraph 사용 경험
- 클라우드 배포 경험
- JavaScript 개발 경험
"""


def test_extract_skills() -> None:
    assert extract_skills("내 경험(Spring Boot, AWS, React)으로 지원 가능해?") == {"spring boot", "aws", "react"}
    assert extract_skills("판교 공고") == set()


def test_spring_boot_counts_as_java_and_rest_needs_check() -> None:
    rows = match(["Python 또는 Java 개발 경험", "REST API 설계 경험"], "필수", {"spring boot"})
    assert [r.status for r in rows] == ["충족", "확인 필요"]
    assert "spring boot" in rows[0].evidence


def test_java_does_not_match_javascript() -> None:
    rows = match(["JavaScript 개발 경험"], "우대", {"java"})
    assert rows[0].status == "부족"


def test_preferred_rows() -> None:
    rows = match(["LlamaIndex, LangGraph 사용 경험", "클라우드 배포 경험"], "우대", {"aws", "react"})
    assert [r.status for r in rows] == ["부족", "충족"]


def test_chat_match_flow_without_llm() -> None:
    msg = "내 경험(Spring Boot, AWS, React)으로 이 공고 지원 가능해?\n" + POSTING
    resp = ChatBot(source=SampleClient()).handle(msg)
    assert resp.intent == "analyze_posting"
    assert "✅ [필수] Python 또는 Java 개발 경험 — 충족" in resp.answer
    assert "🔍 [필수] REST API 설계 경험 — 확인 필요" in resp.answer
    assert "✅ [우대] JavaScript 개발 경험 — 충족" in resp.answer
    assert "지원 여부는 직접 판단" in resp.answer
