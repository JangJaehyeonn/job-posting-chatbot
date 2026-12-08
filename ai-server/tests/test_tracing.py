from datetime import date

from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.schema import NodeWithScore, TextNode

from app.llm import PROMPT_VERSION, SYSTEM_PROMPT, Answerer
from app.saramin import DailyQuota
from app.tracing import DailyStats, LangfuseSink, LLMCall, Tracer, extract_usage, prompt_version


class FakeLLM(CustomLLM):
    reply: str = "답이에요 [1]"
    fail: bool = False

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata(model_name="fake")

    def complete(self, prompt: str, formatted: bool = False, **kwargs):  # type: ignore[override]
        if self.fail:
            raise RuntimeError("boom")
        return CompletionResponse(text=self.reply, raw={"usage": {"input_tokens": 1000, "output_tokens": 200}})

    def stream_complete(self, prompt: str, formatted: bool = False, **kwargs):  # type: ignore[override]
        raise NotImplementedError


class Boom:
    def emit(self, call: LLMCall) -> None:
        raise RuntimeError("down")


def _nodes() -> list[NodeWithScore]:
    return [NodeWithScore(node=TextNode(text="제목\n본문"), score=1.0)]


def _tracer(day: date = date(2026, 12, 8)) -> Tracer:
    return Tracer(stats=DailyStats(0.10, 0.50, today=lambda: day))


def test_prompt_version_is_stable_and_changes_with_prompt() -> None:
    assert PROMPT_VERSION == prompt_version(SYSTEM_PROMPT)
    assert prompt_version("a") == prompt_version("a") != prompt_version("b")


def test_extract_usage_handles_providers() -> None:
    assert extract_usage({"usage": {"input_tokens": 3, "output_tokens": 4}}) == (3, 4)
    assert extract_usage({"prompt_eval_count": 5, "eval_count": 6}) == (5, 6)
    assert extract_usage(None) == (0, 0)


def test_success_is_aggregated_with_cost() -> None:
    tr = _tracer()
    Answerer(llm=FakeLLM(), tracer=tr).answer("질문", _nodes())
    row = tr.stats.summary()[0]
    assert row["calls"] == 1 and row["failures"] == 0
    assert row["input_tokens"] == 1000 and row["output_tokens"] == 200
    assert row["cost_usd"] == round((1000 * 0.10 + 200 * 0.50) / 1e6, 6)


def test_failures_are_counted_not_silent() -> None:
    tr = _tracer()
    ans = Answerer(llm=FakeLLM(fail=True), tracer=tr)
    assert "[1]" in ans.answer("질문", _nodes())
    ans.llm = FakeLLM(reply="  ")
    ans.answer("질문", _nodes())
    assert ans.failures == 2 and tr.stats.summary()[0]["failures"] == 2


def test_quota_exceeded_is_recorded_and_falls_back() -> None:
    tr = _tracer()
    ans = Answerer(llm=FakeLLM(), quota=DailyQuota(0), tracer=tr)
    ans.answer("질문", _nodes())
    assert ans.failures == 1 and tr.stats.summary()[0]["failures"] == 1


def test_no_llm_records_nothing() -> None:
    tr = _tracer()
    Answerer(tracer=tr).answer("질문", _nodes())
    assert tr.stats.summary() == []


def test_days_are_separate_and_sorted() -> None:
    days = [date(2026, 12, 9), date(2026, 12, 8)]
    stats = DailyStats(0.1, 0.5, today=lambda: days.pop(0))
    call = LLMCall("q", [], "p", "v", "m", "r", 1, 1, 10.0, True)
    stats.add(call)
    stats.add(call)
    assert [r["date"] for r in stats.summary()] == ["2026-12-08", "2026-12-09"]


def test_sink_failure_does_not_block_answer_but_is_counted() -> None:
    tr = Tracer(stats=DailyStats(0.1, 0.5), sink=Boom())
    out = Answerer(llm=FakeLLM(), tracer=tr).answer("질문", _nodes())
    assert out == "답이에요 [1]" and tr.trace_errors == 1


def test_langfuse_sink_sends_context_prompt_response_tokens_version() -> None:
    seen: dict = {}

    class Gen:
        def update(self, **kw):
            seen["update"] = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Client:
        def start_as_current_observation(self, **kw):
            seen["start"] = kw
            return Gen()

    LangfuseSink(Client()).emit(LLMCall("q", ["근거"], "프롬프트", "abc12345", "haiku", "응답", 10, 5, 12.0, True))
    assert seen["start"]["input"] == {"question": "q", "contexts": ["근거"], "prompt": "프롬프트"}
    assert seen["start"]["version"] == "abc12345"
    assert seen["update"]["output"] == "응답" and seen["update"]["usage_details"] == {"input": 10, "output": 5}
