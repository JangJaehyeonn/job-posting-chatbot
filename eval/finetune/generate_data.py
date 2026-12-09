"""LoRA 학습용 합성 공고+정답 라벨을 Haiku로 생성한다 (직무 × 형식 × 연차 격자).

학습은 이 생성 데이터로만, 평가는 직접 쓴 공고(`extraction_data.jsonl`)로만 한다.
평가 공고는 생성 프롬프트에 넣지 않는다. 회사명은 가상이고 실제 채용 사이트 공고는 쓰지 않는다 (ADR 0001).

    ANTHROPIC_API_KEY=... python eval/finetune/generate_data.py --target 2000 --max-calls 500 --seed 7
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extract_eval import FIELDS, load_data, normalize  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "generated"

ROLES = [
    "백엔드 개발",
    "프론트엔드 개발",
    "데이터 분석",
    "데이터 엔지니어",
    "UI/UX 디자인",
    "영업",
    "마케팅",
    "인사",
    "회계·재무",
    "물류",
    "서비스·고객응대",
    "의료·보건",
    "교육",
    "제조·생산",
    "기획·PM",
    "건설·시설",
]
FORMATS = {
    "standard": "정형 제목: '주요업무/자격요건/우대사항' 제목 아래 항목 목록",
    "varied": "제각각 제목: '이런 일을 합니다/이런 분을 찾아요/이런 분이면 더 좋아요' 같은 비정형 제목",
    "sentence": "제목 없는 문장형: 제목 줄 없이 문단 속 문장으로 업무·자격·우대를 서술",
    "mixed_list": "필수/우대가 한 목록에 섞인 형식: 항목 끝에 (필수)/(우대) 표시",
    "bilingual": "영한 혼용: What you'll do / Requirements / Nice to have 와 한국어 문장 혼용",
    "long_intro": "긴 회사 소개(3~4문장, 수치·복지 얘기 포함) 뒤에 짧은 요건 목록",
}
YEARS = ["신입", "1~3년", "3~5년", "5년 이상"]

PROMPT = """너는 채용공고 추출 모델 학습용 가상 공고를 쓰는 도구다.
아래 조건마다 공고 1건과 정답 라벨을 만든다.
- 회사명은 실제로 없는 가상 이름 (공고 첫머리에 포함). 실제 공고를 베끼지 않는다.
- 라벨의 required(필수 자격), preferred(우대), duties(주요업무) 항목은 공고 본문에 있는 표현을 한 글자도 바꾸지 않고 그대로 옮긴다.
- 공고에 없는 연봉 금액·날짜는 쓰지 않는다.
- 공고마다 문장과 항목 표현을 다르게 쓴다.

조건:
{cells}

JSON 배열만 출력한다. 각 원소 형식:
{{"posting": "공고 본문", "expected": {{"required": ["..."], "preferred": ["..."], "duties": ["..."]}}}}
배열 길이는 조건 개수와 같다."""


class Completer(Protocol):
    def complete(self, prompt: str) -> Any: ...


def build_grid() -> list[tuple[str, str, str]]:
    """(직무, 형식 키, 연차) 전체 조합. 순서 고정."""
    return list(itertools.product(ROLES, FORMATS, YEARS))


def pick_cells(n: int, seed: int) -> list[tuple[str, str, str]]:
    """격자를 시드로 섞어 n칸을 뽑는다. 격자보다 많으면 순환한다 (같은 시드는 같은 결과)."""
    grid = build_grid()
    random.Random(seed).shuffle(grid)
    return [grid[i % len(grid)] for i in range(n)]


def build_prompt(cells: list[tuple[str, str, str]]) -> str:
    """호출 한 번에 보낼 프롬프트."""
    lines = [f"{i}. 직무: {r} / 형식: {FORMATS[f]} / 연차: {y}" for i, (r, f, y) in enumerate(cells, 1)]
    return PROMPT.format(cells="\n".join(lines))


def parse_response(text: str) -> list[dict[str, Any]] | None:
    """응답에서 JSON 배열을 꺼낸다. 못 읽으면 None."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return [x for x in obj if isinstance(x, dict)] if isinstance(obj, list) else None


def validate(item: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """공고 하나를 검증한다. (정리된 항목, None) 또는 (None, 제외 사유)."""
    posting, exp = item.get("posting"), item.get("expected")
    if not isinstance(posting, str) or not posting.strip() or not isinstance(exp, dict):
        return None, "malformed"
    clean: dict[str, list[str]] = {}
    norm_posting = normalize(posting)
    for k in FIELDS:
        vals = exp.get(k, [])
        if not isinstance(vals, list) or not all(isinstance(v, str) for v in vals):
            return None, "malformed"
        vals = [v.strip() for v in vals if v.strip()]
        for v in vals:
            if v not in posting and normalize(v) not in norm_posting:
                return None, "ungrounded"
        clean[k] = vals
    if not clean["required"] or not clean["duties"]:
        return None, "empty_field"
    return {"posting": posting.strip(), "expected": clean}, None


def eval_fingerprints() -> tuple[set[str], set[str]]:
    """평가 공고의 정규화 본문과 회사 태그. 생성 데이터에 섞이면 제외한다."""
    rows = load_data()
    return {normalize(r["posting"]) for r in rows}, {normalize(r["posting"].split("]")[0]) for r in rows if r["posting"].startswith("[")}


def make_haiku() -> Completer | None:
    """생성용 Haiku. ANTHROPIC_API_KEY가 없으면 None."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ai-server"))
    from llama_index.llms.anthropic import Anthropic

    from app.llm import thinking_off

    model = os.environ.get("GENERATE_MODEL", "claude-haiku-5-5")
    return Anthropic(model=model, temperature=1.0, max_tokens=8000, thinking_dict=thinking_off(model))


def usage_of(resp: Any) -> tuple[int, int]:
    """응답에서 (입력, 출력) 토큰을 읽는다. 없으면 (0, 0)."""
    raw = getattr(resp, "raw", None)
    usage = raw.get("usage") if isinstance(raw, dict) else getattr(raw, "usage", None)
    if usage is None:
        return 0, 0
    get = usage.get if isinstance(usage, dict) else lambda k, d=0: getattr(usage, k, d)
    return int(get("input_tokens", 0) or 0), int(get("output_tokens", 0) or 0)


def _call(llm: Completer, cells: list[tuple[str, str, str]]) -> tuple[list[dict[str, Any]] | None, int, int]:
    """호출 하나. 실패하면 (None, 0, 0)."""
    try:
        resp = llm.complete(build_prompt(cells))
        a, b = usage_of(resp)
        return parse_response(resp.text), a, b
    except Exception as exc:  # noqa: BLE001
        print(f"LLM 호출 실패: {exc}", file=sys.stderr)
        return None, 0, 0


def generate(
    llm: Completer, target: int, max_calls: int, seed: int, per_call: int = 5, price_in: float = 0.10, price_out: float = 0.50, workers: int = 4
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """목표 건수가 찰 때까지, 또는 호출 상한까지 생성한다. (학습 행, 통계)."""
    bad_posts, bad_companies = eval_fingerprints()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    excluded: Counter[str] = Counter()
    roles, fmts = Counter(), Counter()
    calls = failed_calls = tok_in = tok_out = 0
    cells_all = pick_cells(max_calls * per_call, seed)

    def _absorb(cells: list[tuple[str, str, str]], items: list[dict[str, Any]]) -> None:
        for i, item in enumerate(items[: len(cells)]):
            clean, reason = validate(item)
            if clean is None:
                excluded[reason or "malformed"] += 1
                continue
            key = normalize(clean["posting"])
            company = normalize(clean["posting"].split("]")[0]) if clean["posting"].startswith("[") else None
            if key in bad_posts or (company and company in bad_companies):
                excluded["overlaps_eval"] += 1
            elif key in seen:
                excluded["duplicate"] += 1
            elif len(rows) < target:
                seen.add(key)
                role, fmt, years = cells[i]
                rows.append({"posting": clean["posting"], "expected": clean["expected"], "role": role, "format": fmt, "years": years})
                roles[role] += 1
                fmts[fmt] += 1

    while len(rows) < target and calls < max_calls:
        # 여러 호출을 동시에 보낸 뒤, 호출 순서대로 결과를 반영한다 (응답이 같으면 결과도 같다)
        n = min(workers, max_calls - calls)
        batch = [cells_all[(calls + k) * per_call : (calls + k + 1) * per_call] for k in range(n)]
        calls += n
        with ThreadPoolExecutor(max_workers=n) as pool:
            results = list(pool.map(lambda c: _call(llm, c), batch))
        for cells, (items, a, b) in zip(batch, results, strict=True):
            tok_in, tok_out = tok_in + a, tok_out + b
            if items is None:
                failed_calls += 1
                continue
            _absorb(cells, items)
        if len(rows) >= target:
            break
    for n, r in enumerate(rows, 1):
        r["id"] = f"G{n:04d}"
    stats = {
        "count": len(rows), "target": target, "seed": seed, "calls": calls, "failed_calls": failed_calls, "max_calls": max_calls,
        "excluded": dict(sorted(excluded.items())), "format_distribution": dict(sorted(fmts.items())), "role_distribution": dict(sorted(roles.items())),
        "input_tokens": tok_in, "output_tokens": tok_out,
        "estimated_cost_usd": round((tok_in * price_in + tok_out * price_out) / 1_000_000, 4),
    }  # fmt: skip
    return rows, stats


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", type=int, required=True, help="목표 건수")
    ap.add_argument("--max-calls", type=int, required=True, help="LLM 호출 수 상한 (비용 상한)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--per-call", type=int, default=5, help="호출 한 번에 만드는 공고 수")
    ap.add_argument("--price-in", type=float, default=0.10, help="입력 100만 토큰당 USD (Haiku 5.5, 추정용)")
    ap.add_argument("--price-out", type=float, default=0.50, help="출력 100만 토큰당 USD (Haiku 5.5, 추정용)")
    ap.add_argument("--workers", type=int, default=4, help="동시에 보낼 호출 수")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    llm = make_haiku()
    if llm is None:
        print("ANTHROPIC_API_KEY가 없어 생성하지 않습니다.", file=sys.stderr)
        return 2
    rows, stats = generate(llm, args.target, args.max_calls, args.seed, args.per_call, args.price_in, args.price_out, workers=args.workers)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "train.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (args.out_dir / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
