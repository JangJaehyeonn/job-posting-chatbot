"""사용자가 붙여 넣은 공고 본문을 주요업무·필수·우대·근무조건으로 나눈다."""

from __future__ import annotations

import re

from app.models import PostingSections

_HEADINGS: list[tuple[str, re.Pattern[str]]] = [
    ("preferred", re.compile(r"(우대\s*(사항|조건|요건)?|preferred|nice to have|플러스)", re.I)),
    ("required", re.compile(r"(자격\s*(요건|조건)|필수\s*(요건|사항|조건)?|지원\s*자격|requirements?|qualifications?)", re.I)),
    ("duties", re.compile(r"(주요\s*업무|담당\s*업무|업무\s*내용|하는\s*일|responsibilities|what you.?ll do)", re.I)),
    ("conditions", re.compile(r"(근무\s*(조건|형태|지역|시간)|급여|연봉|처우|복리\s*후생|혜택|benefits?)", re.I)),
]

_SALARY = re.compile(r"(\d[\d,]*\s*(만\s*원|만원|원)|연봉\s*\d|월\s*\d+\s*만)")
_BULLET = re.compile(r"^\s*([-•·*▪◦■□▶►※]|\d+[.)]|[①-⑳])\s*")


def _heading_of(line: str) -> str | None:
    stripped = _BULLET.sub("", line).strip().strip("[]【】<>:：#").strip()
    if not stripped or len(stripped) > 25:
        return None
    for name, pattern in _HEADINGS:
        if pattern.search(stripped):
            return name
    return None


def parse_posting(text: str) -> PostingSections:
    """공고 본문을 구간으로 나눈다. 제목 줄을 못 찾으면 빈 결과를 돌려준다."""
    sections = PostingSections()
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading = _heading_of(line)
        if heading:
            current = heading
            continue
        if current is None:
            continue
        item = _BULLET.sub("", line).strip()
        if item:
            getattr(sections, current).append(item)
    sections.salary_mentioned = bool(_SALARY.search(text))
    return sections


def heading_count(text: str) -> int:
    """본문에서 규칙 파서가 알아보는 제목 줄 수."""
    return sum(1 for line in text.splitlines() if _heading_of(line.strip()))


# 제목 없는 문장형 공고용 단서어 (서로 다른 단서가 3개 이상이고 충분히 길 때만 공고로 본다)
_CUES = ("채용", "모집", "지원", "자격", "우대", "담당", "업무", "경력", "신입", "근무", "개발자", "엔지니어", "마감", "전형")
_LONG_TEXT = 100
# "[회사명] 직무명" 같은 첫 줄 (글머리 목록이 여러 개 따라오면 공고로 본다)
_COMPANY_LINE = re.compile(r"^\s*[\[【].{1,30}[\]】]\s*\S")
_RECRUIT_VERB = re.compile(r"(찾습니다|모십니다|모집합니다|채용합니다|함께할 분)")
# "[회사명] OO 채용" 같은 공고 제목 줄
_TITLE_LINE = re.compile(r"^\s*[\[【(].{1,30}[\]】)].*(채용|모집|구인|hiring|recruit)", re.I)
_QUESTION = re.compile(r"[?？]|(될까|할까|인가요|나요|까요|어떻게|궁금)")
_MIN_CUES = 3


def looks_like_posting(text: str) -> bool:
    """메시지가 공고 본문 붙여넣기인지 판단한다. 제목 줄 2개 이상, 또는 긴 글에 공고 단서어 3종 이상.

    "이 공고랑 맞아?" 같은 질문 한 줄 뒤에 공고를 붙인 경우도 있어서, 첫 줄을 뺀 나머지도 본다.
    """
    if _posting_body(text):
        return True
    lines = text.strip().splitlines()
    return len(lines) > 2 and _posting_body("\n".join(lines[1:]))


def _posting_body(text: str) -> bool:
    if len(text) < 80:
        return False
    if heading_count(text) >= 2:
        return True
    # 제목 없는 문장형 공고: 길고 단서어가 많아도 사용자의 질문이면 공고로 보지 않는다
    if _QUESTION.search(text):
        return False
    if len(text) < _LONG_TEXT:
        return False
    first = text.strip().splitlines()[0]
    bullets = sum(1 for ln in text.splitlines() if _BULLET.match(ln) and _BULLET.sub("", ln).strip())
    if _TITLE_LINE.search(first) or (_COMPANY_LINE.search(first) and (bullets >= 3 or _RECRUIT_VERB.search(text))):
        return True
    return sum(1 for c in _CUES if c in text) >= _MIN_CUES
