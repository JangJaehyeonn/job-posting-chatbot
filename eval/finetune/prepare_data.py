"""정답 데이터를 SFT 학습 형식(chat messages JSONL)으로 바꾼다. 평가용 공고는 `hard`에서 고르게 뽑고 나머지는 학습에 쓴다.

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


def split(rows: list[dict[str, object]], held_n: int = 7) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """평가용은 `hard` 공고를 id 순으로 늘어놓고 일정 간격으로 `held_n`건 뽑는다. 나머지는 학습 (겹침 없음, 결정적)."""
    ordered = sorted(rows, key=lambda r: str(r["id"]))
    hard = [r for r in ordered if r.get("difficulty") == "hard"]
    n = min(held_n, len(hard))
    held_ids = {hard[int((i + 0.5) * len(hard) / n)]["id"] for i in range(n)} if n else set()
    return [r for r in ordered if r["id"] not in held_ids], [r for r in ordered if r["id"] in held_ids]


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
