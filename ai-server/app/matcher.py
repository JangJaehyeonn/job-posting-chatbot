"""지원자 경험과 공고 요건을 코드로 대조한다.

작은 LLM이 "Spring Boot 경험 = Java 경험"을 놓쳐 오판한 사례(eval Q21)가 있어,
충족 여부는 규칙으로 판정하고 LLM은 설명만 붙인다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 경험 키워드 → 함께 인정되는 기술
IMPLIES: dict[str, set[str]] = {
    "spring boot": {"java", "spring", "rest api", "백엔드"},
    "spring": {"java", "백엔드"},
    "kotlin": {"jvm", "android"},
    "django": {"python", "rest api", "백엔드"},
    "fastapi": {"python", "rest api", "백엔드"},
    "flask": {"python", "rest api", "백엔드"},
    "node": {"javascript", "rest api", "백엔드"},
    "express": {"javascript", "rest api", "백엔드"},
    "react": {"javascript", "typescript", "프론트엔드"},
    "vue": {"javascript", "프론트엔드"},
    "aws": {"클라우드", "클라우드 배포"},
    "gcp": {"클라우드", "클라우드 배포"},
    "azure": {"클라우드", "클라우드 배포"},
    "docker": {"컨테이너"},
    "kubernetes": {"k8s", "컨테이너"},
    "mysql": {"sql", "db", "데이터베이스"},
    "postgresql": {"sql", "db", "데이터베이스"},
    "langchain": {"llm"},
    "langgraph": {"llm", "에이전트"},
    "llamaindex": {"llm", "rag"},
}
# 경험이 있어도 '설계·운영 수준'은 확인이 필요한 요건 표현
NEEDS_CHECK = re.compile(r"(설계|운영|리딩|\d+\s*년|이상)")


@dataclass(frozen=True)
class MatchRow:
    requirement: str
    kind: str  # "필수" | "우대"
    status: str  # "충족" | "확인 필요" | "부족"
    evidence: str


def extract_skills(message: str) -> set[str]:
    """메시지에서 지원자 경험 목록을 뽑는다. 예: '내 경험(Spring Boot, AWS, React)'."""
    m = re.search(r"(?:경험|스펙|이력|기술)\s*[(:：]\s*([^)\n]+)", message)
    if not m:
        return set()
    raw = re.split(r"[,/·]|\s및\s|\s그리고\s", m.group(1))
    return {s.strip().lower() for s in raw if s.strip()}


def expand(skills: set[str]) -> dict[str, str]:
    """경험과 그로부터 인정되는 기술 → 근거 경험."""
    known: dict[str, str] = {s: s for s in skills}
    for s in skills:
        for key, implied in IMPLIES.items():
            if key in s:
                for t in implied:
                    known.setdefault(t, s)
    return known


def _alternatives(requirement: str) -> list[str]:
    text = re.sub(r"(사용|개발|활용|실무)?\s*(경험|능력|역량|가능자|이해)\b.*$", "", requirement).strip()
    parts = re.split(r"\s*(?:또는|혹은|or|,|/)\s*", text, flags=re.I)
    return [p.strip().lower() for p in parts if p.strip()]


def _contains(haystack: str, needle: str) -> bool:
    """영문은 단어 경계를 지켜 찾는다 (java가 javascript에 걸리지 않게)."""
    return re.search(rf"(?<![a-z]){re.escape(needle)}(?![a-z])", haystack) is not None


def match(requirements: list[str], kind: str, skills: set[str]) -> list[MatchRow]:
    known = expand(skills)
    rows: list[MatchRow] = []
    for req in requirements:
        hit = next(((alt, known[k]) for alt in _alternatives(req) for k in known if _contains(alt, k) or _contains(k, alt)), None)
        if hit is None:
            rows.append(MatchRow(req, kind, "부족", "입력한 경험에 없음"))
            continue
        alt, source = hit
        evidence = f"'{source}' 경험" + ("" if source == alt else f" → {alt}")
        status = "확인 필요" if NEEDS_CHECK.search(req) else "충족"
        rows.append(MatchRow(req, kind, status, evidence))
    return rows


def format_rows(rows: list[MatchRow]) -> str:
    mark = {"충족": "✅", "확인 필요": "🔍", "부족": "❌"}
    return "\n".join(f"{mark[r.status]} [{r.kind}] {r.requirement} — {r.status} ({r.evidence})" for r in rows)
