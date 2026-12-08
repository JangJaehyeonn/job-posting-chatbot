"""평가 답변 자동 채점.

사람이 하던 채점 중 규칙으로 잡을 수 있는 것을 코드로 옮긴다.
- 근거 검색: 정답 섹션이 1위/상위 3개 근거에 들어 있는가
- 금지 표현: 근거에 없는 연봉 금액·날짜를 지어냈는가, 지원 결정을 대신 내렸는가
- 근거 번호: LLM 답변에 [1] 같은 근거 표시가 있는가
- 필수 포함: 경험 대조처럼 정답이 정해진 판정 문구가 들어 있는가
"""

from __future__ import annotations

import re
from typing import Any

# 모든 답변에 적용: 지원 여부를 대신 결정하는 표현
DECISION = re.compile(r"(지원하세요|지원하시길|지원하는 것을 추천|합격할 수 있|합격할 거|자격은 충분|자격이 충분)")
CITATION = re.compile(r"\[\d+\]")


def score_row(question: dict[str, Any], answer: str, sources: list[str], llm_called: bool) -> dict[str, Any]:
    """문항 하나를 채점한다. 해당 없는 항목은 None."""
    gold = question.get("gold_section")
    hit1 = hit3 = None
    if gold:
        hit1 = bool(sources) and gold in sources[0]
        hit3 = any(gold in s for s in sources[:3])

    violations = [p for p in question.get("must_not", []) if re.search(p, answer)]
    if DECISION.search(answer):
        violations.append("지원 결정 대신 내림")

    missing = [s for s in question.get("must_include", []) if s not in answer]
    return {
        "retrieval_hit1": hit1,
        "retrieval_hit3": hit3,
        "violations": violations,
        "missing": missing,
        "cited": bool(CITATION.search(answer)) if llm_called else None,
    }


def _rate(values: list[bool | None]) -> float | None:
    known = [v for v in values if v is not None]
    return round(sum(known) / len(known), 3) if known else None


def summarize(scores: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "retrieval_hit1": _rate([s["retrieval_hit1"] for s in scores]),
        "retrieval_hit3": _rate([s["retrieval_hit3"] for s in scores]),
        "violation_count": sum(len(s["violations"]) for s in scores),
        "must_include_missing": sum(len(s["missing"]) for s in scores),
        "citation_rate": _rate([s["cited"] for s in scores]),
    }
