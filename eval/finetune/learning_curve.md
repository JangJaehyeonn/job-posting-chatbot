# LoRA 학습 곡선 (학습 데이터 양별)

학습은 Haiku가 만든 가상 공고(`generated/train.jsonl`)로만, 평가는 직접 쓴 `hard` 공고 57건 전부로 한다.
생성 데이터로 평가하면 점수가 부풀려지므로 평가 공고는 생성·학습에 쓰지 않는다. 같은 시드의 부분집합이라 작은 건수는 큰 건수에 포함된다.

> 이전 기록(학습 41건·평가 7건)은 평가 세트가 달라 이 표와 직접 비교하지 않는다. 직접 쓴 easy 21건 학습(`--train-source handwritten`)을 기준선 행으로 함께 잰다.

## 0. 데이터 생성 (사람이 Eval 워크플로 또는 로컬에서, 비용 상한 $3)

```
ANTHROPIC_API_KEY=... python eval/finetune/generate_data.py --target 2000 --max-calls 500 --seed 7
ANTHROPIC_API_KEY=... python eval/finetune/audit_generated.py --sample 100   # 통과율 → generated/audit.json
```

`generated/stats.json`의 건수·제외 사유·추정 비용을 확인하고 `generated/`를 Colab으로 가져온다.

## 1. Colab 셀 (T4 GPU)

```
!git clone https://github.com/JangJaehyeonn/job-posting-chatbot
%cd job-posting-chatbot
!pip install -q -e ./ai-server transformers peft trl datasets accelerate bitsandbytes
# generated/train.jsonl 을 eval/finetune/generated/ 에 올린다
```

건수마다 아래 셀을 한 번씩 돌린다 (`N` = 200, 500, 1000, 2000).

```
N = 200
!python eval/finetune/prepare_data.py --train-source generated --train-size {N} --out-dir eval/finetune/out/n{N}
!python eval/finetune/train_lora.py --train-file eval/finetune/out/n{N}/train.jsonl --heldout eval/finetune/out/n{N}/heldout_ids.json --adapter-dir eval/finetune/out/n{N}/adapter --predictions-out eval/finetune/out/n{N}/predictions.json --stats-out eval/finetune/out/n{N}/train_stats.json
!python eval/extract_eval.py --predictions eval/finetune/out/n{N}/predictions.json --heldout eval/finetune/out/n{N}/heldout_ids.json --out eval/results/extract-lora-n{N}.json
```

직접 쓴 easy 학습 기준선(41건 대신 21건):

```
!python eval/finetune/prepare_data.py --train-source handwritten --out-dir eval/finetune/out/hand
!python eval/finetune/train_lora.py --train-file eval/finetune/out/hand/train.jsonl --heldout eval/finetune/out/hand/heldout_ids.json --adapter-dir eval/finetune/out/hand/adapter --predictions-out eval/finetune/out/hand/predictions.json --stats-out eval/finetune/out/hand/train_stats.json
!python eval/extract_eval.py --predictions eval/finetune/out/hand/predictions.json --heldout eval/finetune/out/hand/heldout_ids.json --out eval/results/extract-lora-hand.json
```

비교 기준(같은 평가 공고 57건):

```
!python eval/extract_eval.py --rule --heldout eval/finetune/out/hand/heldout_ids.json --out eval/results/extract-rule-hard57.json
!ANTHROPIC_API_KEY=... python eval/extract_eval.py --haiku --heldout eval/finetune/out/hand/heldout_ids.json --out eval/results/extract-haiku-hard57.json
```

## 2. 결과 (측정 후 채운다)

| 학습 데이터 | 건수 | 스텝 | 학습 시간(초) | hard F1 | 파싱 실패 |
|---|---|---|---|---|---|
| 직접 쓴 easy | 21 | | | | |
| 생성 | 41 | | | | |
| 생성 | 200 | | | | |
| 생성 | 500 | | | | |
| 생성 | 1000 | | | | |
| 생성 | 2000 | | | | |
| (기준) 규칙 파서 | - | - | - | | |
| (기준) Haiku 프롬프트 | - | - | - | | |

생성 데이터 검수 통과율: __% (`generated/audit.json`, 표본 100건)
