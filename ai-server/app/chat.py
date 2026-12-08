"""질문 의도에 따라 공고 검색·본문 분석·상담원 이관을 고른다.

LLM 답변 생성은 WBS 3.3에서 LlamaIndex로 붙인다. 지금은 근거를 그대로 보여주는 규칙 기반 답변이다.
"""

from __future__ import annotations

import re

from app.models import ChatResponse, Posting, Source
from app.posting_parser import looks_like_posting, parse_posting
from app.risk import detect_risks
from app.saramin import JobSource, QuotaExceeded

_HANDOFF = re.compile(r"(사람|상담원|담당자).{0,6}(연결|이랑|하고|대화)|직접\s*물어")
_STOP = {
    "공고",
    "채용",
    "뭐",
    "있어",
    "있나",
    "알려줘",
    "찾아줘",
    "추천",
    "좀",
    "보여줘",
    "어디",
    "신입",
    "?",
    "회사",
    "자리",
    "있을까",
    "있니",
}


def extract_keywords(message: str) -> str:
    """검색어로 쓸 단어만 남긴다."""
    tokens = re.findall(r"[0-9A-Za-z가-힣+#.]+", message)
    kept: list[str] = []
    for tok in tokens:
        base = re.sub(r"(에서|으로|에|의|은|는|이|가|을|를|도|만|요)$", "", tok)
        if base and base not in _STOP and len(base) > 1:
            kept.append(base)
    return " ".join(kept)


def _format_posting(p: Posting) -> str:
    parts = [f"• {p.company} — {p.title}"]
    meta = [x for x in [p.location, p.experience, p.salary or "연봉 공고에 없음", p.expires_at and f"마감 {p.expires_at}"] if x]
    parts.append("  " + " · ".join(meta))
    return "\n".join(parts)


def handle(message: str, source: JobSource) -> ChatResponse:
    """메시지 하나에 답한다."""
    text = message.strip()

    if _HANDOFF.search(text):
        return ChatResponse(
            answer="상담원에게 대화를 넘길게요. 답변이 준비되면 이 창으로 알려드립니다.",
            intent="handoff",
            handoff_suggested=True,
        )

    if looks_like_posting(text):
        sec = parse_posting(text)
        risks = detect_risks(text)
        lines = ["붙여 주신 공고를 나눠 봤어요."]
        if sec.duties:
            lines.append("\n[주요 업무]\n" + "\n".join(f"• {d}" for d in sec.duties[:5]))
        lines.append("\n[필수 요건]\n" + ("\n".join(f"• {r}" for r in sec.required) or "• 공고에서 찾지 못했어요"))
        lines.append("\n[우대 사항] (없어도 지원 가능)\n" + ("\n".join(f"• {r}" for r in sec.preferred) or "• 없음"))
        lines.append("\n[연봉] " + ("공고에 금액이 있어요." if sec.salary_mentioned else "공고에 금액이 없어요. 면접 단계에서 확인이 필요해요."))
        if risks:
            lines.append("\n⚠ 주의: " + ", ".join(f"{r.kind}('{r.evidence}')" for r in risks) + " 문구가 있어요. 지원 전에 회사 정보를 꼭 확인하세요.")
        return ChatResponse(answer="\n".join(lines), intent="analyze_posting", risks=risks)

    keywords = extract_keywords(text)
    try:
        postings = source.search(keywords, count=5)
    except QuotaExceeded as exc:
        return ChatResponse(answer=f"{exc} 내일 다시 시도해 주세요.", intent="search", handoff_suggested=True)

    if not postings:
        return ChatResponse(
            answer=f"'{keywords or text}'에 맞는 공고를 찾지 못했어요. 직무나 지역을 바꿔서 물어봐 주세요.",
            intent="search",
        )
    sample_note = "\n\n※ 지금은 샘플 데이터입니다(실제 공고 아님)." if any(p.sample for p in postings) else ""
    answer = f"'{keywords}' 관련 공고 {len(postings)}건이에요.\n\n" + "\n".join(_format_posting(p) for p in postings) + sample_note
    return ChatResponse(
        answer=answer,
        intent="search",
        sources=[Source(title=f"{p.company} {p.title}", url=p.url) for p in postings],
    )
