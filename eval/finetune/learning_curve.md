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

## 2. 결과 (2026-12-09, Kaggle T4, Qwen2.5-1.5B-Instruct LoRA r=16, 3 epoch)

평가: 직접 쓴 `hard` 공고 57건 (학습·생성에 쓰지 않음). 학습: Haiku 생성 공고의 시드 고정 부분집합.

| 학습 데이터 | 건수 | 스텝 | 학습 시간 | hard F1 |
|---|---|---|---|---|
| 생성 | 41 | 33 | 75초 | 0.8065 |
| 생성 | 200 | 150 | 335초 | 0.8767 |
| 생성 | 500 | 375 | 850초 | 0.8737 |
| 생성 | 1,000 | 750 | 1,727초 | 0.8919 |
| 생성 | 1,594 | 1,197 | 2,784초 | **0.9069** |
| (기준) 규칙 파서 | - | - | - | 0.5185 |
| (기준) Haiku 5.5 프롬프트 | - | - | - | 0.9280 |

생성 데이터: 1,594건 (목표 2,000, 호출 500회 상한, 근거 없는 라벨 551건·빈 칸 338건 자동 제외), 추정 비용 $0.74.
생성 데이터 검수 통과율: 98.8% (Sonnet, 표본 100건 중 판정 85건에서 84건 통과, 15건은 검수 응답 형식 오류로 판정 못 함).

### 해석
- 데이터 41건에서 200건으로 늘릴 때 F1이 0.81 → 0.88로 가장 크게 오르고, 200~500건 구간은 평평하다. 1,000건 이후 다시 올라 1,594건에서 **0.907로 Haiku(0.928)와 0.02 차이**까지 좁혔다.
- 학습 시간은 건수에 거의 비례한다 (1,594건 약 46분, T4 1장).
- 같은 41건이라도 직접 쓴 공고(이전 7건 평가 0.70)보다 생성 공고 학습이 높게 나왔지만, 평가 세트가 달라(7건 vs 57건) 직접 비교하지 않는다.
- 결론: **1.5B 소형 모델을 생성 데이터 약 1,600건으로 LoRA 학습하면 요건 추출에서 API 모델의 98% 수준**이다. 외부 API를 못 쓰는 사내 설치형 환경에서는 LoRA 모델로 대체할 수 있다. 운영은 정확도가 조금 더 높고 관리가 쉬운 Haiku를 유지한다.
- 한계: 생성 데이터도 Haiku가 만들었으므로 Haiku의 판단 방식을 배운 셈이다 (지식 증류). 평가 공고는 사람이 직접 써서 이 편향을 줄였다.
