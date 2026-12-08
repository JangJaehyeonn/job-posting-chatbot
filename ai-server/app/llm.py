"""LLM 공급자 선택과 근거 기반 답변 생성.

LLM_PROVIDER
- none (기본): LLM 없이 근거 문장을 그대로 보여준다. CI와 키 없는 환경용.
- ollama: 로컬 모델 (개발·평가). OLLAMA_MODEL 기본 qwen3.5:4b.
- anthropic: Claude (실운영). ANTHROPIC_MODEL 기본 claude-haiku-5-5. 하루 호출 상한으로 비용을 막는다.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field

from llama_index.core.llms import LLM
from llama_index.core.schema import NodeWithScore

from app.saramin import DailyQuota, QuotaExceeded
from app.tracing import LLMCall, Tracer, extract_usage, prompt_version

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """너는 취업준비생을 돕는 채용공고 상담 챗봇이다.
규칙:
1. 아래 [근거]에 있는 내용으로만 답한다. 근거에 없는 사실(연봉 금액, 합격 여부, 회사 내부 사정)은 지어내지 말고 "제공된 자료로는 알 수 없어요"라고 말한다.
2. 답 끝에 사용한 근거 번호를 [1]처럼 붙인다.
3. 지원 여부 같은 결정은 대신 내리지 말고, 판단에 필요한 기준만 정리한다.
4. 한국어로, 5문장 이내로 짧게 답한다."""


PROMPT_VERSION = prompt_version(SYSTEM_PROMPT)


def build_prompt(question: str, contexts: list[str]) -> str:
    blocks = "\n\n".join(f"[{i}] {c}" for i, c in enumerate(contexts, 1))
    return f"{SYSTEM_PROMPT}\n\n[근거]\n{blocks}\n\n[질문]\n{question}\n\n[답변]"


def make_llm() -> LLM | None:
    """환경 변수에 맞는 LLM을 만든다. 설정이 없으면 None."""
    provider = os.environ.get("LLM_PROVIDER", "none").lower()
    if provider == "ollama":
        from llama_index.llms.ollama import Ollama

        return Ollama(
            model=os.environ.get("OLLAMA_MODEL", "qwen3.5:4b"),
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0.1,
            request_timeout=120.0,
            # 생각 과정 출력을 끄면 응답이 빨라지고 답변에 섞이지 않는다
            thinking=os.environ.get("OLLAMA_THINKING", "false").lower() == "true",
        )
    if provider == "anthropic":
        from llama_index.llms.anthropic import Anthropic

        model = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
        return Anthropic(
            model=model,
            temperature=0.1,
            max_tokens=int(os.environ.get("ANTHROPIC_MAX_TOKENS", "1500")),
            # 생각 과정이 응답 토큰 한도를 먼저 써서 답이 잘리던 문제를 막는다
            thinking_dict=thinking_off(model),
        )
    return None


def thinking_off(model: str) -> dict[str, str]:
    """모델별로 생각 과정을 끄는 설정. Sonnet 5.5는 'disabled'를 받지 않고 'between_tools'를 쓴다."""
    return {"type": "disabled"} if "haiku" in model else {"type": "between_tools"}


@dataclass
class Answerer:
    """근거를 받아 답을 만든다. LLM이 없거나 실패하면 근거 문장을 그대로 돌려준다."""

    llm: LLM | None = None
    quota: DailyQuota = field(default_factory=lambda: DailyQuota(int(os.environ.get("LLM_DAILY_LIMIT", "2000"))))
    failures: int = 0
    tracer: Tracer = field(default_factory=Tracer)

    @property
    def mode(self) -> str:
        return "extractive" if self.llm is None else type(self.llm).__name__

    def _trace(self, question: str, contexts: list[str], prompt: str, response: str, started: float, ok: bool, reason: str, raw: object = None) -> None:
        tokens_in, tokens_out = extract_usage(raw)
        model = str(getattr(self.llm, "model", "") or self.mode)
        latency_ms = (time.perf_counter() - started) * 1000
        self.tracer.record(LLMCall(question, contexts, prompt, PROMPT_VERSION, model, response, tokens_in, tokens_out, latency_ms, ok, reason))

    def complete_guarded(self, purpose: str, prompt: str) -> str | None:
        """LLM을 한 번 부른다 (하루 상한·추적·실패 집계 공유). 못 부르거나 실패하면 None이고 failures에 센다."""
        if self.llm is None:
            return None
        started = time.perf_counter()
        try:
            self.quota.take()
        except QuotaExceeded:
            self.failures += 1
            log.warning("LLM daily limit reached; skipping %s", purpose)
            self._trace(purpose, [], prompt, "", started, False, "quota")
            return None
        try:
            resp = self.llm.complete(prompt)
            text = resp.text.strip()
            if text:
                self._trace(purpose, [], prompt, text, started, True, "", resp.raw)
                return text
            self.failures += 1
            log.warning("LLM returned empty text for %s", purpose)
            self._trace(purpose, [], prompt, "", started, False, "empty", resp.raw)
        except Exception as exc:  # noqa: BLE001 - LLM 장애는 서비스를 멈추지 않는다
            self.failures += 1
            log.warning("LLM call failed for %s: %s", purpose, exc)
            self._trace(purpose, [], prompt, "", started, False, "error")
        return None

    def answer(self, question: str, nodes: list[NodeWithScore]) -> str:
        contexts = [n.node.get_content() for n in nodes]
        if self.llm is not None:
            prompt = build_prompt(question, contexts)
            started = time.perf_counter()
            try:
                self.quota.take()
            except QuotaExceeded:
                self.failures += 1
                log.warning("LLM daily limit reached; falling back to extractive answer")
                self._trace(question, contexts, prompt, "", started, False, "quota")
                return extractive(contexts)
            try:
                resp = self.llm.complete(prompt)
                stop = (
                    getattr(resp.raw, "stop_reason", None) if resp.raw is not None and not isinstance(resp.raw, dict) else (resp.raw or {}).get("stop_reason")
                )
                text = resp.text.strip()
                if stop == "max_tokens":
                    log.warning("LLM answer hit max_tokens; answer may be cut")
                if text:
                    self._trace(question, contexts, prompt, text, started, True, "", resp.raw)
                    return text
                self.failures += 1
                log.warning("LLM returned empty text; falling back")
                self._trace(question, contexts, prompt, "", started, False, "empty", resp.raw)
            except Exception as exc:  # noqa: BLE001 - LLM 장애는 서비스를 멈추지 않는다
                self.failures += 1
                log.warning("LLM call failed: %s", exc)
                self._trace(question, contexts, prompt, "", started, False, "error")
        return extractive(contexts)


def extractive(contexts: list[str]) -> str:
    """LLM 없이 가장 관련 있는 근거 한 단락을 보여준다."""
    top = contexts[0]
    title, _, body = top.partition("\n")
    return f"[{title}]\n{body.strip()} [1]"
