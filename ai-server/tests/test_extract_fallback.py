"""규칙 파서가 못 읽는 공고를 LLM 추출로 넘기는 경로 테스트 (가짜 LLM)."""

import json
import sys
from pathlib import Path

from app.chat import ChatBot
from app.llm import Answerer
from app.posting_parser import heading_count, looks_like_posting
from app.saramin import DailyQuota, SampleClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
from extract_eval import load_data  # noqa: E402

HARD = [r for r in load_data() if r["difficulty"] == "hard"][:3]
SENTENCES = (
    "서울 성수동의 모아랩에서 백엔드 개발자를 모집합니다. Java 서비스 개발 경험이 3년 이상이면 지원할 수 있고, "
    "Kafka 운영 경험이 있으면 우대합니다. 정산 배치 시스템을 담당하게 되며 주 4일 근무합니다. 마감은 이번 달 말입니다."
)


class FakeResp:
    def __init__(self, text: str) -> None:
        self.text = text
        self.raw = None


class FakeLLM:
    def __init__(self, text: str | Exception) -> None:
        self.text = text
        self.calls = 0

    def complete(self, prompt: str) -> FakeResp:
        self.calls += 1
        if isinstance(self.text, Exception):
            raise self.text
        return FakeResp(self.text)


def _bot(llm: FakeLLM | None, limit: int = 10) -> ChatBot:
    return ChatBot(source=SampleClient(), answerer=Answerer(llm=llm, quota=DailyQuota(limit)))  # type: ignore[arg-type]


def test_hard_postings_go_through_llm() -> None:
    for row in HARD:
        llm = FakeLLM(json.dumps(row["expected"], ensure_ascii=False))
        resp = _bot(llm).handle(row["posting"])
        assert llm.calls == 1, row["id"]
        for item in row["expected"]["required"]:
            assert item in resp.answer, (row["id"], item)


def test_without_llm_rule_result_is_kept() -> None:
    row = HARD[0]
    resp = _bot(None).handle(row["posting"])
    assert resp.intent == "analyze_posting"
    assert "공고에서 찾지 못했어요" in resp.answer


def test_llm_failure_falls_back_and_counts() -> None:
    bot = _bot(FakeLLM(RuntimeError("boom")))
    resp = bot.handle(HARD[0]["posting"])
    assert "공고에서 찾지 못했어요" in resp.answer
    assert bot.answerer.failures == 1


def test_unreadable_output_counts_failure() -> None:
    bot = _bot(FakeLLM("not json"))
    bot.handle(HARD[0]["posting"])
    assert bot.answerer.failures == 1


def test_daily_limit_is_shared() -> None:
    llm = FakeLLM("{}")
    bot = _bot(llm, limit=0)
    bot.handle(HARD[0]["posting"])
    assert llm.calls == 0 and bot.answerer.failures == 1


def test_rule_readable_posting_skips_llm() -> None:
    from tests.test_core import POSTING

    llm = FakeLLM("{}")
    _bot(llm).handle(POSTING)
    assert llm.calls == 0


def test_sentence_style_posting_is_recognized() -> None:
    assert heading_count(SENTENCES) == 0
    assert looks_like_posting(SENTENCES)
    assert not looks_like_posting("판교 AI 신입 공고 있어? " * 10)


def test_long_question_is_not_a_posting() -> None:
    from app.chat import ChatBot
    from app.posting_parser import looks_like_posting
    from app.saramin import SampleClient

    q = (
        "신입인데 경력 우대라고 적혀 있는 채용 공고에 지원해도 될까요? 자격요건은 거의 맞는데 우대사항이 하나도 없어서 "
        "정말 고민이에요. 담당 업무는 백엔드 개발이고 근무지는 판교예요. 어떻게 해야 할까요?"
    )
    assert not looks_like_posting(q)
    assert ChatBot(source=SampleClient()).handle(q).intent == "knowledge"


def test_all_extraction_dataset_postings_are_recognized() -> None:
    import json
    from pathlib import Path

    from app.posting_parser import looks_like_posting

    path = Path(__file__).resolve().parents[2] / "eval" / "extraction_data.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [r["id"] for r in rows if not looks_like_posting(r["posting"])] == []
