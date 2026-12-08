"""규칙 파서가 못 읽는 공고를 LLM(Haiku)으로 요건 추출한다. 프롬프트·파서는 eval과 같은 것을 쓴다."""

from __future__ import annotations

import json

from app.models import PostingSections
from app.posting_parser import heading_count

FIELDS = ("required", "preferred", "duties")

EXTRACT_PROMPT = """너는 채용공고에서 요건을 뽑아내는 도구다.
아래 [공고]에서 항목을 있는 그대로(원문 표현 유지, 요약·추가 금지) 뽑아 JSON만 출력한다.
공고에 없는 항목은 만들지 않고, 해당 구간이 없으면 빈 배열로 둔다.
형식: {{"required": ["필수 자격요건"], "preferred": ["우대사항"], "duties": ["주요업무"]}}

[공고]
{posting}

[JSON]"""


def parse_json_output(text: str) -> dict[str, list[str]] | None:
    """모델 출력에서 JSON 객체를 꺼낸다. 못 읽으면 None (빈 결과로 덮지 않는다)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    return {k: [str(x) for x in obj.get(k, []) if isinstance(x, str)] if isinstance(obj.get(k, []), list) else [] for k in FIELDS}


def needs_llm(sections: PostingSections, text: str) -> bool:
    """규칙 파서가 필수·우대를 못 찾았거나 제목을 2개 미만으로 찾았으면 True."""
    return not sections.required or not sections.preferred or heading_count(text) < 2


def merge(rule: PostingSections, extracted: dict[str, list[str]]) -> PostingSections:
    """LLM 추출로 요건·업무를 채운다. 근무조건·연봉 언급은 규칙 파서 결과를 그대로 둔다."""
    return rule.model_copy(update={k: extracted[k] for k in FIELDS})
