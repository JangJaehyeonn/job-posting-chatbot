"""정답 데이터를 SFT 학습 형식(chat messages JSONL)으로 바꾼다. 평가는 직접 쓴 `hard` 공고 전부, 학습은 생성 데이터(또는 직접 쓴 easy).

python eval/finetune/prepare_data.py --out-dir eval/finetune/out
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extract_eval import EXTRACT_PROMPT, FIELDS, load_data  # noqa: E402


def to_example(row: dict[str, object]) -> dict[str, object]:
    """공고 하나를 user/assistant 대화 한 쌍으로 만든다 (필드 순서 고정)."""
    answer = {k: row["expected"][k] for k in FIELDS}  # type: ignore[index]
    return {
        "id": row["id"],
        "messages": [
            {"role": "user", "content": EXTRACT_PROMPT.format(posting=row["posting"])},
            {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)},
        ],
    }


def split(rows: list[dict[str, object]]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """직접 쓴 공고를 (학습 후보, 평가용)으로 나눈다. 평가용은 `hard` 전부, 학습 후보는 나머지(easy). id 순, 결정적."""
    ordered = sorted(rows, key=lambda r: str(r["id"]))
    return [r for r in ordered if r.get("difficulty") != "hard"], [r for r in ordered if r.get("difficulty") == "hard"]


def subset(rows: list[dict[str, object]], size: int | None, seed: int = 42) -> list[dict[str, object]]:
    """시드 고정 부분집합. 같은 시드에서 작은 크기는 큰 크기의 부분집합이 된다 (학습 곡선용). 결과는 id 순."""
    ordered = sorted(rows, key=lambda r: str(r["id"]))
    if size is None or size >= len(ordered):
        return ordered
    order = list(range(len(ordered)))
    random.Random(seed).shuffle(order)
    return [ordered[i] for i in sorted(order[:size])]


def load_generated(path: Path) -> list[dict[str, object]]:
    """`generate_data.py`가 만든 학습 데이터를 읽는다."""
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=Path("eval/finetune/out"))
    ap.add_argument("--train-source", choices=["generated", "handwritten"], default="generated", help="학습 데이터 출처 (평가는 항상 직접 쓴 hard 공고 전부)")
    ap.add_argument("--train-size", type=int, help="학습 건수 (시드 고정 부분집합). 생략하면 전부")
    ap.add_argument("--generated", type=Path, default=Path("eval/finetune/generated/train.jsonl"))
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    hand_train, held = split(load_data())
    pool = load_generated(args.generated) if args.train_source == "generated" else hand_train
    train = subset(pool, args.train_size, args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "train.jsonl").write_text("\n".join(json.dumps(to_example(r), ensure_ascii=False) for r in train) + "\n", encoding="utf-8")
    (args.out_dir / "heldout_ids.json").write_text(json.dumps([r["id"] for r in held]), encoding="utf-8")
    print(f"train {len(train)}건({args.train_source}), 평가용 {len(held)}건 → {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
