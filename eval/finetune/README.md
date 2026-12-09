# 요건 추출 LoRA 학습 실행 방법

GitHub Actions에는 GPU가 없어 CI에서는 학습하지 않는다. 아래는 Colab 무료 GPU(T4)에서 재현하는 순서다.

1. Colab 런타임을 **T4 GPU**로 바꾸고 저장소를 받는다.
   ```
   !git clone https://github.com/JangJaehyeonn/job-posting-chatbot
   %cd job-posting-chatbot
   !pip install -q -e ./ai-server transformers peft trl datasets accelerate bitsandbytes
   ```
2. 학습/평가 데이터를 나눈다 (48건 중 `hard`에서 고르게 뽑은 7건이 평가, 나머지 41건 학습).
   ```
   !python eval/finetune/prepare_data.py
   ```
3. 학습하고 평가용 공고를 예측한다 (기본 모델 `Qwen/Qwen2.5-1.5B-Instruct`, 3 epoch). T4에서 약 2분 걸린다 (학습 41건, 약 30 스텝).
   ```
   !python eval/finetune/train_lora.py
   ```
4. LoRA 점수를 계산한다.
   ```
   !python eval/extract_eval.py --predictions eval/finetune/out/predictions.json --heldout eval/finetune/out/heldout_ids.json --out eval/results/extract-lora.json
   ```
5. 같은 평가용 공고로 Haiku 점수를 계산한다 (API 키는 Colab Secrets/환경 변수로만 넣는다).
   ```
   !ANTHROPIC_API_KEY=... python eval/extract_eval.py --haiku --heldout eval/finetune/out/heldout_ids.json --out eval/results/extract-haiku.json
   ```
6. 규칙 파서 기준선도 같은 평가용 공고로 계산한다 (키 불필요).
   ```
   !python eval/extract_eval.py --rule --heldout eval/finetune/out/heldout_ids.json --out eval/results/extract-rule-heldout.json
   ```
7. 세 요약의 F1을 `eval/REPORT.md`의 "요건 추출: LoRA vs 프롬프트" 표에 채운다.

정답 데이터는 직접 쓴 가상 공고뿐이다. 평가용 공고는 학습에 쓰지 않는다.

## 학습 데이터 확대 (생성 데이터)

학습 데이터를 Haiku로 1,000~2,000건 만들어 데이터 양별 곡선을 잰다. 생성·검수·Colab 셀·결과 표는 `learning_curve.md`.
평가는 직접 쓴 `hard` 공고 57건 전부이며 생성 프롬프트와 학습에 쓰지 않는다. 위 2번의 `prepare_data.py`는 이제 `--train-source generated|handwritten`, `--train-size N`을 받는다.
