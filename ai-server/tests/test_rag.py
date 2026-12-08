from __future__ import annotations

from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.llms.callbacks import llm_completion_callback
from llama_index.core.schema import QueryBundle

from app.chat import ChatBot
from app.llm import Answerer, build_prompt
from app.rag import BigramBM25Retriever, char_bigrams, load_knowledge_nodes
from app.saramin import DailyQuota, SampleClient


class EchoLLM(CustomLLM):
    """프롬프트를 받아 고정 답을 돌려주는 테스트용 LLM."""

    last_prompt: str = ""

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata(model_name="echo")

    @llm_completion_callback()
    def complete(self, prompt: str, formatted: bool = False, **kwargs: object) -> CompletionResponse:
        self.last_prompt = prompt
        return CompletionResponse(text="LLM 답변 [1]")

    @llm_completion_callback()
    def stream_complete(self, prompt: str, formatted: bool = False, **kwargs: object):  # type: ignore[override]
        raise NotImplementedError


class BrokenLLM(EchoLLM):
    @llm_completion_callback()
    def complete(self, prompt: str, formatted: bool = False, **kwargs: object) -> CompletionResponse:
        raise RuntimeError("ollama down")


def test_char_bigrams_ignore_particles_effect() -> None:
    assert "우대" in char_bigrams("우대사항이")
    assert char_bigrams("a") == []


def test_knowledge_nodes_are_sections() -> None:
    nodes = load_knowledge_nodes()
    sections = {n.metadata["section"] for n in nodes}
    assert "FDE (Forward Deployed Engineer)" in sections
    assert all(n.text for n in nodes)


def test_retriever_finds_right_section() -> None:
    r = BigramBM25Retriever(load_knowledge_nodes())
    top = r.retrieve(QueryBundle("FDE가 뭐 하는 직무야?"))[0]
    assert top.node.metadata["section"].startswith("FDE")
    top = r.retrieve(QueryBundle("석사 우대면 학사는 떨어져?"))[0]
    assert "석사" in top.node.metadata["section"]


def test_knowledge_answer_without_llm_is_extractive() -> None:
    bot = ChatBot(source=SampleClient())
    resp = bot.handle("신입인데 경력 우대라고 적혀 있으면 지원해도 돼?")
    assert resp.intent == "knowledge"
    assert "경력 우대" in resp.answer
    assert resp.sources and resp.sources[0].url == ""


def test_knowledge_answer_uses_llm_with_grounding_prompt() -> None:
    llm = EchoLLM()
    bot = ChatBot(source=SampleClient(), answerer=Answerer(llm=llm))
    resp = bot.handle("AX 엔지니어랑 AI 엔지니어 차이가 뭐야?")
    assert resp.answer == "LLM 답변 [1]"
    assert "근거에 없는 사실" in llm.last_prompt and "[1]" in llm.last_prompt


def test_llm_failure_falls_back() -> None:
    bot = ChatBot(source=SampleClient(), answerer=Answerer(llm=BrokenLLM()))
    resp = bot.handle("FDE가 뭐 하는 직무야?")
    assert resp.intent == "knowledge" and "고객" in resp.answer


def test_llm_daily_limit_falls_back() -> None:
    llm = EchoLLM()
    answerer = Answerer(llm=llm, quota=DailyQuota(1))
    bot = ChatBot(source=SampleClient(), answerer=answerer)
    assert bot.handle("FDE가 뭐 하는 직무야?").answer == "LLM 답변 [1]"
    assert bot.handle("FDE가 뭐 하는 직무야?").answer != "LLM 답변 [1]"


def test_unknown_question_falls_back_to_handoff() -> None:
    resp = ChatBot(source=SampleClient()).handle("오늘 점심 메뉴 추천해 줘")
    assert resp.intent == "fallback" and resp.handoff_suggested


def test_risk_question() -> None:
    resp = ChatBot(source=SampleClient()).handle("고수익 보장, 텔레그램으로 연락 달라는 공고인데 괜찮아?")
    assert resp.intent == "risk_check"
    assert {r.kind for r in resp.risks} == {"고수익 강조", "외부 메신저 유도"}


def test_salary_question_is_not_search() -> None:
    resp = ChatBot(source=SampleClient()).handle("연봉이 안 적힌 공고는 보통 얼마 줘?")
    assert resp.intent == "knowledge"
    assert "추정하지 않" in resp.answer


def test_build_prompt_numbers_contexts() -> None:
    p = build_prompt("질문", ["가", "나"])
    assert "[1] 가" in p and "[2] 나" in p


class EmptyLLM(EchoLLM):
    @llm_completion_callback()
    def complete(self, prompt: str, formatted: bool = False, **kwargs: object) -> CompletionResponse:
        return CompletionResponse(text="   ", raw={"stop_reason": "max_tokens"})


def test_empty_llm_answer_falls_back() -> None:
    bot = ChatBot(source=SampleClient(), answerer=Answerer(llm=EmptyLLM()))
    resp = bot.handle("FDE가 뭐 하는 직무야?")
    assert resp.answer.strip() and "고객" in resp.answer


def test_anthropic_thinking_disabled(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.llm import make_llm

    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    llm = make_llm()
    assert llm is not None
    assert llm.thinking_dict == {"type": "disabled"}  # type: ignore[attr-defined]
    assert llm.max_tokens == 1500  # type: ignore[attr-defined]


def test_thinking_off_per_model() -> None:
    from app.llm import thinking_off

    assert thinking_off("claude-haiku-5-5") == {"type": "disabled"}
    assert thinking_off("claude-sonnet-5-5") == {"type": "between_tools"}


def test_unrelated_low_score_context_is_dropped() -> None:
    r = BigramBM25Retriever(load_knowledge_nodes())
    nodes = r.retrieve(QueryBundle("사기 허위 공고 위험 신호 확인 방법 체크카드 보내 달라는 재택 알바"))
    sections = [n.node.metadata["section"] for n in nodes]
    assert "AX 엔지니어" not in sections
    assert sections[0] == "자주 나오는 위험 신호"
