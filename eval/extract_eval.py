"""요건 추출 정확도 측정: 공고 본문 → 필수/우대/주요업무 JSON.

프롬프트 방식(Claude Haiku)과, 학습이 끝난 LoRA 모델의 출력을 같은 정답 데이터·같은 F1로 비교한다.
정답 데이터(`extraction_data.jsonl`)의 공고는 모두 직접 쓴 가상 공고다.

사용법:
    # 점수 계산만 (API 키 불필요): 예측 파일 {id: {required, preferred, duties}} 을 채점
    python eval/extract_eval.py --predictions preds.json
    # 규칙 파서 기준선 (ai-server/app/posting_parser.py, API 키 불필요)
    python eval/extract_eval.py --rule --out eval/results/extract-rule.json
    # Haiku 프롬프트 방식 실행 (ANTHROPIC_API_KEY 필요, 호출 실패 건수를 요약에 남긴다)
    ANTHROPIC_API_KEY=... python eval/extract_eval.py --haiku --out eval/results/extract-haiku.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai-server"))

DATA = Path(__file__).resolve().parent / "extraction_data.jsonl"
FIELDS = ("required", "preferred", "duties")

EXTRACT_PROMPT = """너는 채용공고에서 요건을 뽑아내는 도구다.
아래 [공고]에서 항목을 있는 그대로(원문 표현 유지, 요약·추가 금지) 뽑아 JSON만 출력한다.
공고에 없는 항목은 만들지 않고, 해당 구간이 없으면 빈 배열로 둔다.
형식: {{"required": ["필수 자격요건"], "preferred": ["우대사항"], "duties": ["주요업무"]}}

[공고]
{posting}

[JSON]"""


class Completer(Protocol):
    def complete(self, prompt: str) -> Any: ...


def load_data(path: Path = DATA) -> list[dict[str, Any]]:
    """정답 데이터를 읽는다 (한 줄에 공고 하나)."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normalize(item: str) -> str:
    """비교용 정규화: 공백·구두점 차이는 무시한다."""
    return re.sub(r"[\s·,.\-]+", "", item).lower()


def prf(pred: list[str], gold: list[str]) -> tuple[int, int, int]:
    """항목 단위 (맞힌 수, 예측 수, 정답 수). 중복 예측은 한 번만 센다."""
    p = {normalize(x) for x in pred if x.strip()}
    g = {normalize(x) for x in gold if x.strip()}
    return len(p & g), len(p), len(g)


def f1(tp: int, n_pred: int, n_gold: int) -> float:
    """정밀도·재현율의 조화평균. 예측과 정답이 모두 비면 1.0."""
    if n_pred == 0 and n_gold == 0:
        return 1.0
    if tp == 0:
        return 0.0
    precision, recall = tp / n_pred, tp / n_gold
    return 2 * precision * recall / (precision + recall)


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


def extract_with_rule(posting: str) -> dict[str, list[str]]:
    """규칙 파서(`app/posting_parser.py`) 기준선: 제목 줄로만 구간을 나눈다."""
    from app.posting_parser import parse_posting

    sections = parse_posting(posting)
    return {k: list(getattr(sections, k)) for k in FIELDS}


def score_by_difficulty(data: list[dict[str, Any]], predictions: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`difficulty`(easy/hard)별 점수. 값이 없는 공고는 easy로 본다."""
    out: dict[str, dict[str, Any]] = {}
    for level in sorted({r.get("difficulty", "easy") for r in data}):
        subset = [r for r in data if r.get("difficulty", "easy") == level]
        out[level] = score(subset, predictions)
    return out


def score(data: list[dict[str, Any]], predictions: dict[str, dict[str, list[str]] | None]) -> dict[str, Any]:
    """항목 단위 micro F1(필드별·전체)과 파싱 실패 건수. 예측이 없거나 파싱 실패한 공고는 빈 예측으로 채점한다."""
    totals = {k: [0, 0, 0] for k in FIELDS}
    unparsed: list[str] = []
    for row in data:
        pred = predictions.get(row["id"])
        if pred is None:
            unparsed.append(row["id"])
            pred = {k: [] for k in FIELDS}
        for k in FIELDS:
            for i, v in enumerate(prf(pred.get(k, []), row["expected"][k])):
                totals[k][i] += v
    per_field = {k: round(f1(*totals[k]), 4) for k in FIELDS}
    overall = round(f1(*(sum(totals[k][i] for k in FIELDS) for i in range(3))), 4)
    return {"n": len(data), "f1": overall, "f1_by_field": per_field, "unparsed": sorted(unparsed)}


def make_haiku() -> Completer | None:
    """프롬프트 방식용 Haiku. ANTHROPIC_API_KEY가 없으면 None."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from llama_index.llms.anthropic import Anthropic

    from app.llm import thinking_off

    model = os.environ.get("EXTRACT_MODEL", "claude-haiku-5-5")
    return Anthropic(model=model, temperature=0.0, max_tokens=1500, thinking_dict=thinking_off(model))


def extract_with_llm(llm: Completer, posting: str) -> dict[str, list[str]] | None:
    """프롬프트 방식 추출 하나. 호출·파싱 실패는 None (건수는 호출한 쪽이 센다)."""
    try:
        return parse_json_output(llm.complete(EXTRACT_PROMPT.format(posting=posting)).text)
    except Exception as exc:  # noqa: BLE001
        print(f"LLM 호출 실패: {exc}", file=sys.stderr)
        return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--predictions", type=Path, help="예측 JSON 파일 {id: {required, preferred, duties}}")
    ap.add_argument("--rule", action="store_true", help="규칙 파서 기준선으로 예측까지 실행")
    ap.add_argument("--haiku", action="store_true", help="Haiku 프롬프트 방식으로 예측까지 실행")
    ap.add_argument("--out", type=Path, help="요약 저장 경로")
    ap.add_argument("--heldout", type=Path, help="이 id 목록(JSON)의 공고만 채점 (LoRA와 같은 평가용 공고로 비교할 때)")
    args = ap.parse_args(argv)
    data = load_data()
    if args.heldout:
        keep = set(json.loads(args.heldout.read_text(encoding="utf-8")))
        data = [r for r in data if r["id"] in keep]
    if args.rule:
        preds: dict[str, Any] = {row["id"]: extract_with_rule(row["posting"]) for row in data}
    elif args.haiku:
        llm = make_haiku()
        if llm is None:
            print("ANTHROPIC_API_KEY가 없어 Haiku 추출을 실행하지 않습니다.", file=sys.stderr)
            return 2
        preds = {row["id"]: extract_with_llm(llm, row["posting"]) for row in data}
    elif args.predictions:
        preds = json.loads(args.predictions.read_text(encoding="utf-8"))
    else:
        ap.error("--predictions, --rule, --haiku 중 하나가 필요합니다")
    summary = score(data, preds)
    summary["by_difficulty"] = score_by_difficulty(data, preds)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.out:
        args.out.write_text(json.dumps({"summary": summary, "predictions": preds}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
