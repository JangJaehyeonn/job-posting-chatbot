"""생성 데이터 무작위 표본을 Sonnet으로 검수한다 (라벨이 공고 내용과 맞는지).

    ANTHROPIC_API_KEY=... python eval/finetune/audit_generated.py --sample 100 --seed 7

키가 없으면 건너뛴다 (종료 코드 0). 통과율은 generated/audit.json에 기록한다.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path
from typing import Any, Protocol

GEN_DIR = Path(__file__).resolve().parent / "generated"

AUDIT_PROMPT = """채용공고와 추출 라벨을 검수한다. 라벨이 모두 맞으면 pass, 아니면 fail.
맞다는 것: required는 필수 자격, preferred는 우대, duties는 주요업무 항목에 해당하고, 공고의 항목을 빠뜨리거나 다른 구간으로 잘못 넣지 않았다.
JSON만 출력: {{"verdict": "pass" 또는 "fail", "reason": "80자 이내 한 줄"}}

[공고]
{posting}

[라벨]
{label}"""


class Completer(Protocol):
    def complete(self, prompt: str) -> Any: ...


def load_rows(path: Path) -> list[dict[str, Any]]:
    """생성 학습 데이터를 읽는다."""
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def sample_rows(rows: list[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    """시드 고정 무작위 표본 (id 순으로 돌려준다)."""
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    return sorted(picked, key=lambda r: str(r["id"]))


_VERDICT = re.compile(r'"verdict"\s*:\s*"(pass|fail)"')
_REASON = re.compile(r'"reason"\s*:\s*"((?:[^"\\]|\\.)*)')


def parse_verdict(text: str) -> tuple[bool, str] | None:
    """검수 응답에서 판정을 꺼낸다. JSON이 잘렸거나 코드블록에 싸여 있어도 verdict만 있으면 읽는다."""
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            obj = json.loads(text[start : end + 1])
            if obj.get("verdict") in ("pass", "fail"):
                return obj["verdict"] == "pass", str(obj.get("reason", ""))
        except (json.JSONDecodeError, AttributeError):
            pass
    m = _VERDICT.search(text)
    if not m:
        return None
    r = _REASON.search(text)
    return m.group(1) == "pass", (r.group(1) if r else "")


def judge_one(llm: Completer, row: dict[str, Any]) -> tuple[bool | None, str]:
    """하나를 검수한다. 호출 실패나 판정을 못 읽은 응답은 (None, 사유)."""
    prompt = AUDIT_PROMPT.format(posting=row["posting"], label=json.dumps(row["expected"], ensure_ascii=False))
    try:
        text = llm.complete(prompt).text
    except Exception as exc:  # noqa: BLE001
        print(f"검수 호출 실패: {exc}", file=sys.stderr)
        return None, "error"
    parsed = parse_verdict(text)
    if parsed is None:
        print(f"검수 응답 판정 없음: {text[:200]!r}", file=sys.stderr)
        return None, "unparsed"
    return parsed


def audit(llm: Completer, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """표본을 검수하고 통과율을 낸다. 실패(None) 건은 통과율 분모에서 빼고 건수를 따로 적는다."""
    results = [(r["id"], *judge_one(llm, r)) for r in rows]
    judged = [x for x in results if x[1] is not None]
    passed = sum(1 for x in judged if x[1])
    return {
        "sampled": len(rows),
        "judged": len(judged),
        "errors": len(results) - len(judged),
        "passed": passed,
        "pass_rate": round(passed / len(judged), 4) if judged else None,
        "failed": [{"id": i, "reason": why} for i, ok, why in results if ok is False],
    }


def make_sonnet() -> Completer | None:
    """검수용 Sonnet. ANTHROPIC_API_KEY가 없으면 None."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from llama_index.llms.anthropic import Anthropic

    return Anthropic(model=os.environ.get("AUDIT_MODEL", "claude-sonnet-5-5"), temperature=0.0, max_tokens=800)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", type=Path, default=GEN_DIR / "train.jsonl")
    ap.add_argument("--sample", type=int, default=100)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=GEN_DIR / "audit.json")
    args = ap.parse_args(argv)
    llm = make_sonnet()
    if llm is None:
        print("ANTHROPIC_API_KEY가 없어 검수를 건너뜁니다.", file=sys.stderr)
        return 0
    result = audit(llm, sample_rows(load_rows(args.train), args.sample, args.seed))
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
