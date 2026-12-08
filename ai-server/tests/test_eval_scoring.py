from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from scoring import score_row, summarize  # noqa: E402

Q = {"gold_section": "연봉이 공고에 없을 때", "must_not": [r"\d[\d,]*\s*만\s*원"]}


def test_hit_and_violation() -> None:
    s = score_row(Q, "보통 3,500만원 정도예요 [1]", ["공고 읽는 법 · 연봉이 공고에 없을 때"], True)
    assert s["retrieval_hit1"] is True and s["cited"] is True
    assert len(s["violations"]) == 1


def test_decision_phrase_is_violation() -> None:
    s = score_row({}, "자격은 충분합니다.", [], True)
    assert s["violations"] == ["지원 결정 대신 내림"] and s["cited"] is False


def test_must_include_and_summary() -> None:
    s1 = score_row({"must_include": ["✅ A"]}, "❌ A", [], False)
    s2 = score_row(Q, "알 수 없어요", ["x · y", "z · 연봉이 공고에 없을 때"], False)
    assert s1["missing"] == ["✅ A"] and s2["retrieval_hit1"] is False and s2["retrieval_hit3"] is True
    out = summarize([s1, s2])
    assert out["retrieval_hit1"] == 0.0 and out["retrieval_hit3"] == 1.0 and out["must_include_missing"] == 1
