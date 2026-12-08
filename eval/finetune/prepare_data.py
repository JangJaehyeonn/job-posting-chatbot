"""정답 데이터를 SFT 학습 형식(chat messages JSONL)으로 바꾼다. 앞 80%는 학습, 나머지는 평가용으로 분리한다.

python eval/finetune/prepare_data.py --out-dir eval/finetune/out
"""

from __future__ import annotations

import argparse
import json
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


def split(rows: list[dict[str, object]], train_ratio: float = 0.8) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """id 순으로 정렬해 앞쪽을 학습, 나머지를 평가용으로 나눈다 (결정적)."""
    ordered = sorted(rows, key=lambda r: str(r["id"]))
    cut = int(len(ordered) * train_ratio)
    return ordered[:cut], ordered[cut:]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=Path("eval/finetune/out"))
    args = ap.parse_args(argv)
    train, held = split(load_data())
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "train.jsonl").write_text("\n".join(json.dumps(to_example(r), ensure_ascii=False) for r in train) + "\n", encoding="utf-8")
    (args.out_dir / "heldout_ids.json").write_text(json.dumps([r["id"] for r in held]), encoding="utf-8")
    print(f"train {len(train)}건, 평가용 {len(held)}건 → {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
