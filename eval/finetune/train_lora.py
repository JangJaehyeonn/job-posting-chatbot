"""요건 추출 LoRA 학습 + 평가용 공고 예측 (Colab 무료 T4 GPU 기준).

의존성은 Colab에서만 설치한다 (저장소의 ai-server 의존성에 넣지 않는다):
    pip install -q transformers peft trl datasets accelerate bitsandbytes

실행 순서는 eval/finetune/README.md 참고. GPU 없는 CI에서는 실행하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extract_eval import EXTRACT_PROMPT, load_data, parse_json_output  # noqa: E402

DEFAULT_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL, help="작은 오픈 모델 (Hugging Face 이름)")
    ap.add_argument("--train-file", "--train", dest="train", type=Path, default=Path("eval/finetune/out/train.jsonl"))
    ap.add_argument("--heldout", type=Path, default=Path("eval/finetune/out/heldout_ids.json"))
    ap.add_argument("--adapter-dir", type=Path, default=Path("eval/finetune/out/adapter"))
    ap.add_argument("--predictions-out", type=Path, default=Path("eval/finetune/out/predictions.json"))
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--stats-out", type=Path, default=Path("eval/finetune/out/train_stats.json"), help="학습 시간·스텝 수 기록")
    args = ap.parse_args(argv)

    # 무거운 import는 여기서: --help와 문법 검사가 GPU 환경 없이도 되도록
    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=torch.float16, device_map="auto")
    lora = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM")
    ds = load_dataset("json", data_files=str(args.train), split="train").remove_columns(["id"])
    cfg = SFTConfig(
        output_dir=str(args.adapter_dir),
        num_train_epochs=args.epochs,
        learning_rate=args.lr,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=4,
        logging_steps=5,
        save_strategy="no",
        fp16=True,
        seed=args.seed,
        report_to="none",
    )
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds, peft_config=lora, processing_class=tok)
    started = time.time()
    trainer.train()
    elapsed = round(time.time() - started, 1)
    args.stats_out.parent.mkdir(parents=True, exist_ok=True)
    args.stats_out.write_text(
        json.dumps(
            {"train_file": str(args.train), "train_examples": len(ds), "epochs": args.epochs, "steps": trainer.state.global_step, "train_seconds": elapsed},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"학습 {len(ds)}건, {trainer.state.global_step}스텝, {elapsed}초")
    trainer.model.save_pretrained(args.adapter_dir)

    # 평가용 공고만 예측한다 (학습에 쓰지 않은 것). 못 읽은 출력은 None으로 남겨 점수에서 실패로 센다.
    held = set(json.loads(args.heldout.read_text(encoding="utf-8")))
    preds: dict[str, object] = {}
    trainer.model.eval()
    for row in (r for r in load_data() if r["id"] in held):
        messages = [{"role": "user", "content": EXTRACT_PROMPT.format(posting=row["posting"])}]
        prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tok(prompt, return_tensors="pt").to(trainer.model.device)
        with torch.no_grad():
            out = trainer.model.generate(**inputs, max_new_tokens=512, do_sample=False)
        preds[row["id"]] = parse_json_output(tok.decode(out[0][inputs["input_ids"].shape[1] :], skip_special_tokens=True))
    args.predictions_out.write_text(json.dumps(preds, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"예측 {len(preds)}건 저장: {args.predictions_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
