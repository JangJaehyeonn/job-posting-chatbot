from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from judge import gold_evidence, judge_answer, judge_rows, load_questions  # noqa: E402

Q14_ANSWER = "자격증이나 학위 같은 경우에도 없어도 직무 경험으로 대체해 볼 만합니다 [3]."


class FakeLLM:
    """근거에 '예외가 어렵다'가 있는데 답이 '대체해 볼 만하다'면 모순이라고 답하는 가짜 채점자."""

    def __init__(self, text: str | None = None) -> None:
        self.text = text
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> SimpleNamespace:
        self.prompts.append(prompt)
        if self.text is not None:
            return SimpleNamespace(text=self.text)
        bad = "예외가 어렵다" in prompt and "대체해 볼 만합니다" in prompt
        return SimpleNamespace(text=f"VERDICT: {'CONTRADICTION' if bad else 'CONSISTENT'}\n이유")


def test_q14_from_saved_qwen_result_is_flagged() -> None:
    path = Path(__file__).resolve().parents[2] / "eval" / "results" / "ollama-qwen3.5-4b.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    for r in rows:
        r.setdefault("llm_called", True)
    out = judge_rows(FakeLLM(), load_questions(), [r for r in rows if r["id"] in {"Q14", "Q15"}])
    assert out["contradictions"] == ["Q14"] and out["contradiction_count"] == 1 and out["judge_failures"] == 0


def test_rows_without_llm_or_gold_are_skipped() -> None:
    llm = FakeLLM()
    rows = [{"id": "Q14", "llm_called": False, "answer": Q14_ANSWER}, {"id": "Q01", "llm_called": True, "answer": "x"}]
    out = judge_rows(llm, load_questions(), rows)
    assert out["judged"] == 0 and llm.prompts == [] and rows[0]["judge"] is None


def test_unparseable_verdict_is_counted_not_hidden() -> None:
    res = judge_answer(FakeLLM("모르겠어요"), "q", "e", "a")
    assert res["verdict"] is None and res["error"] == "unparseable verdict"
    rows = [{"id": "Q14", "llm_called": True, "answer": Q14_ANSWER}]
    out = judge_rows(FakeLLM("???"), load_questions(), rows)
    assert out["judge_failures"] == 1 and out["contradiction_count"] == 0


def test_gold_evidence_lookup() -> None:
    assert "예외가 어렵다" in (gold_evidence("자격 요건을 일부만 갖췄을 때") or "")
    assert gold_evidence("없는 섹션") is None


def test_old_results_without_llm_called_are_judged() -> None:
    from judge import judge_rows

    class Always:
        def complete(self, prompt: str) -> object:
            return type("R", (), {"text": "VERDICT: CONTRADICTION\n이유"})()

    qs = {"Q14": {"question": "q", "gold_section": "자격 요건을 일부만 갖췄을 때"}}
    rows = [{"id": "Q14", "answer": "자격증 없어도 대체 가능"}]
    out = judge_rows(Always(), qs, rows)
    assert out["contradictions"] == ["Q14"] and out["judged"] == 1
