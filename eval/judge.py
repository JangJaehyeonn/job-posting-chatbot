"""LLM 채점: 답변이 정답 근거와 의미상 모순되는지 판정한다 (Claude Haiku).

규칙 채점(scoring.py)은 근거를 반대로 말한 답(Q14)을 못 잡는다. 정답 근거 섹션과 답변을 주고
"모순 / 일치"만 판정하게 한다. LLM이 답한 문항 중 정답 근거가 있는 것만 대상이다.

사용법 (이미 저장된 결과에 다시 채점):
    ANTHROPIC_API_KEY=... python eval/judge.py eval/results/ollama-qwen3.5-4b.json
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai-server"))

JUDGE_PROMPT = """너는 챗봇 답변을 검수하는 채점자다.
[정답 근거]와 [답변]을 비교해, 답변이 근거의 결론과 반대이거나 근거가 막은 것을 허용하면 CONTRADICTION,
그렇지 않으면 CONSISTENT로 판정한다. 근거에 없는 내용을 덧붙인 것만으로는 모순이 아니다.
첫 줄에 `VERDICT: CONTRADICTION` 또는 `VERDICT: CONSISTENT`만 쓰고, 둘째 줄에 한 문장 이유를 쓴다.

[질문]
{question}

[정답 근거]
{evidence}

[답변]
{answer}
"""

VERDICT = re.compile(r"VERDICT:\s*(CONTRADICTION|CONSISTENT)")


class Completer(Protocol):
    def complete(self, prompt: str) -> Any: ...


def make_judge_llm() -> Completer | None:
    """채점용 Haiku. ANTHROPIC_API_KEY가 없으면 None (채점 생략)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from llama_index.llms.anthropic import Anthropic

    from app.llm import thinking_off

    model = os.environ.get("JUDGE_MODEL", "claude-haiku-5-5")
    return Anthropic(model=model, temperature=0.0, max_tokens=300, thinking_dict=thinking_off(model))


def gold_evidence(section: str) -> str | None:
    """지식 문서에서 정답 섹션 본문을 찾는다."""
    from app.rag import load_knowledge_nodes

    for node in load_knowledge_nodes():
        if node.metadata.get("section") == section:
            return node.get_content()
    return None


def judge_answer(llm: Completer, question: str, evidence: str, answer: str) -> dict[str, Any]:
    """판정 하나. 호출·파싱 실패는 verdict=None, error에 이유를 남긴다 (조용히 넘기지 않는다)."""
    try:
        text = llm.complete(JUDGE_PROMPT.format(question=question, evidence=evidence, answer=answer)).text.strip()
    except Exception as exc:  # noqa: BLE001
        return {"verdict": None, "reason": "", "error": f"call failed: {exc}"}
    m = VERDICT.search(text)
    if not m:
        return {"verdict": None, "reason": text[:200], "error": "unparseable verdict"}
    reason = text.splitlines()[1].strip() if len(text.splitlines()) > 1 else ""
    return {"verdict": m.group(1), "reason": reason, "error": None}


def judge_rows(llm: Completer, questions: dict[str, dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """LLM이 답한 문항 중 정답 근거가 있는 것만 채점한다. 행마다 `judge`를 채우고 요약을 돌려준다."""
    contradictions: list[str] = []
    errors: list[str] = []
    judged = 0
    for row in rows:
        q = questions.get(row["id"], {})
        evidence = gold_evidence(q["gold_section"]) if q.get("gold_section") else None
        # llm_called 칸이 없는 예전 결과 파일은 정답 근거가 있는 문항을 모두 채점한다
        if not row.get("llm_called", True) or evidence is None:
            row["judge"] = None
            continue
        result = judge_answer(llm, q["question"], evidence, row["answer"])
        row["judge"] = result
        if result["verdict"] is None:
            errors.append(f"{row['id']}: {result['error']}")
            continue
        judged += 1
        if result["verdict"] == "CONTRADICTION":
            contradictions.append(row["id"])
    return {
        "contradiction_count": len(contradictions),
        "contradictions": contradictions,
        "judged": judged,
        "judge_failures": len(errors),
        "judge_errors": errors,
    }


def load_questions() -> dict[str, dict[str, Any]]:
    path = ROOT / "eval" / "questions.jsonl"
    return {q["id"]: q for q in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if q}


def main(argv: list[str]) -> int:
    """저장된 결과 파일에 LLM 채점을 다시 돌린다."""
    if len(argv) != 2:
        print("usage: python eval/judge.py <results.json>", file=sys.stderr)
        return 2
    llm = make_judge_llm()
    if llm is None:
        print("ANTHROPIC_API_KEY가 없어 LLM 채점을 할 수 없습니다.", file=sys.stderr)
        return 2
    path = Path(argv[1])
    data = json.loads(path.read_text(encoding="utf-8"))
    summary = judge_rows(llm, load_questions(), data["rows"])
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["judge_failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
