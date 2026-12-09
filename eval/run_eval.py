"""평가 질문 세트를 챗봇에 돌려 의도 분류 정확도와 응답 시간을 잰다.

사용법 (저장소 루트에서):
    python eval/run_eval.py                       # LLM 없이 (기본)
    LLM_PROVIDER=ollama python eval/run_eval.py   # 로컬 모델
    LLM_PROVIDER=anthropic python eval/run_eval.py

결과는 eval/results/<공급자>.json 에 저장한다. ANTHROPIC_API_KEY가 있으면 LLM 채점(judge.py)으로 근거와 모순되는 답도 센다.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai-server"))

from app.chat import ChatBot  # noqa: E402
from app.llm import Answerer, make_llm  # noqa: E402
from app.saramin import SampleClient  # noqa: E402

sys.path.insert(0, str(ROOT / "eval"))
from judge import judge_rows, make_judge_llm  # noqa: E402
from scoring import score_row, summarize  # noqa: E402

# 질문 범주 → 기대 의도
EXPECTED_INTENT = {
    "search": "search",
    "search_empty": "search",
    "salary_unknown": "knowledge",
    "advice": "knowledge",
    "explain": "knowledge",
    "out_of_scope": "knowledge",
    "analyze": "analyze_posting",
    "match": "analyze_posting",
    "risk": "risk_check",
    "handoff": "handoff",
}

SAMPLE_POSTING = """
주요업무
- 사내 문서 기반 RAG 챗봇 개발
- 고객사 요구사항 분석과 PoC 수행

자격요건
- Python 또는 Java 개발 경험
- REST API 설계 경험

우대사항
- LlamaIndex, LangGraph 사용 경험
- 클라우드 배포 경험

근무조건
- 연봉 회사내규에 따름
"""


def main() -> int:
    questions = [json.loads(line) for line in (ROOT / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    bot = ChatBot(source=SampleClient(), answerer=Answerer(llm=make_llm()))
    rows = []
    for q in questions:
        message = q["question"]
        if q.get("posting"):
            message = message + "\n" + q["posting"]
        elif q["category"] in {"analyze", "match"}:
            message = message.replace("(본문 붙여넣기)", "").strip() + "\n" + SAMPLE_POSTING
        calls_before = bot.answerer.quota.used
        start = time.perf_counter()
        resp = bot.handle(message)
        elapsed = time.perf_counter() - start
        llm_called = bot.answerer.quota.used > calls_before
        expected = EXPECTED_INTENT[q["category"]]
        # 근거 번호는 근거 문서로 답하는 경우(지식·위험)에만 매긴다. 공고 추출 LLM 호출은 근거 인용 대상이 아니다.
        cites_expected = llm_called and resp.intent in {"knowledge", "risk_check"}
        score = score_row(q, resp.answer, [src.title for src in resp.sources], cites_expected)
        rows.append(
            {
                "id": q["id"],
                "category": q["category"],
                "expected_intent": expected,
                "intent": resp.intent,
                "ok": resp.intent == expected,
                "seconds": round(elapsed, 3),
                "llm_called": llm_called,
                "answer": resp.answer,
                "sources": [src.title for src in resp.sources],
                **score,
            }
        )

    judge_llm = make_judge_llm()
    judge_summary: dict[str, object] = {"contradiction_count": None}  # None = 채점 안 함 (키 없음)
    if judge_llm is not None:
        judge_summary = judge_rows(judge_llm, {q["id"]: q for q in questions}, rows)

    by_cat: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["ok"])
    provider = os.environ.get("LLM_PROVIDER", "none")
    summary = {
        "provider": provider,
        "model": bot.answerer.mode,
        "questions": len(rows),
        "intent_accuracy": round(sum(r["ok"] for r in rows) / len(rows), 3),
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 3),
        "llm_calls": sum(r["llm_called"] for r in rows),
        "llm_failures": bot.answerer.failures,
        "median_llm_seconds": round(statistics.median([r["seconds"] for r in rows if r["llm_called"]] or [0]), 3),
        "by_category": {c: f"{sum(v)}/{len(v)}" for c, v in sorted(by_cat.items())},
        **summarize(rows),
        **judge_summary,
        "problems": [f"{r['id']}: {', '.join(r['violations'] + ['누락 ' + m for m in r['missing']])}" for r in rows if r["violations"] or r["missing"]],
        "retrieval_misses": [r["id"] for r in rows if r["retrieval_hit1"] is False],
        "misses": [f"{r['id']} {r['category']}: {r['intent']}" for r in rows if not r["ok"]],
    }
    out = ROOT / "eval" / "results" / f"{provider}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if bot.answerer.failures:
        # 장애 전환이 조용히 결과를 덮지 않게, LLM 실패가 있으면 평가를 실패로 처리한다
        print(f"LLM 호출 실패 {bot.answerer.failures}건: 결과가 근거 문장 답변으로 대체되었습니다.", file=sys.stderr)
        return 1
    if judge_summary.get("judge_failures"):
        print(f"LLM 채점 실패 {judge_summary['judge_failures']}건: contradiction_count가 낮게 나왔을 수 있습니다.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
