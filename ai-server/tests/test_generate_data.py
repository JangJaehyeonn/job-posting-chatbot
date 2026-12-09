"""LoRA 학습 데이터 생성·검수 도구 테스트 (가짜 LLM, API 키 불필요)."""

import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval" / "finetune"))

from audit_generated import audit, parse_verdict, sample_rows  # noqa: E402
from extract_eval import load_data  # noqa: E402
from generate_data import build_grid, generate, parse_response, pick_cells, validate  # noqa: E402
from prepare_data import subset  # noqa: E402


class Resp:
    def __init__(self, text: str) -> None:
        self.text = text
        self.raw = {"usage": {"input_tokens": 100, "output_tokens": 200}}


def item(n: int, bad: str | None = None) -> dict[str, object]:
    posting = f"[가상회사{n}] 개발자\n주요업무\n- 서버 개발 {n}\n자격요건\n- 자바 경험 {n}\n우대사항\n- 클라우드 경험"
    exp = {"required": [f"자바 경험 {n}"], "preferred": ["클라우드 경험"], "duties": [f"서버 개발 {n}"]}
    if bad == "ungrounded":
        exp["required"] = ["본문에 없는 항목"]
    return {"posting": posting, "expected": exp}


class FakeLLM:
    def __init__(self, replies: list[str | Exception]) -> None:
        self.replies, self.calls = replies, 0
        self._lock = threading.Lock()

    def complete(self, prompt: str) -> Resp:
        with self._lock:  # 동시 호출에서도 응답이 겹치지 않게
            r = self.replies[self.calls % len(self.replies)]
            self.calls += 1
        if isinstance(r, Exception):
            raise r
        return Resp(r)


def test_parse_response() -> None:
    assert parse_response('설명 [{"a": 1}, 3]') == [{"a": 1}]
    assert parse_response("배열 없음") is None
    assert parse_response("[깨진") is None


def test_validate_grounding_and_fields() -> None:
    ok, why = validate(item(1))
    assert ok and why is None
    assert validate(item(1, "ungrounded"))[1] == "ungrounded"
    assert validate({"posting": "x"})[1] == "malformed"
    spaced = item(2)
    spaced["expected"]["required"] = ["자바경험 2"]  # type: ignore[index]
    assert validate(spaced)[0] is not None  # 공백 차이는 정규화 후 근거로 인정
    empty = item(3)
    empty["expected"]["duties"] = []  # type: ignore[index]
    assert validate(empty)[1] == "empty_field"


def test_generate_filters_dedups_and_counts() -> None:
    reply = json.dumps([item(1), item(1), item(2, "ungrounded"), item(3)])
    llm = FakeLLM([reply, "JSON 아님", RuntimeError("boom")])
    rows, stats = generate(llm, target=10, max_calls=3, seed=1, per_call=5)
    assert llm.calls == 3 and stats["calls"] == 3 and stats["failed_calls"] == 2
    assert [r["id"] for r in rows] == ["G0001", "G0002"]
    assert stats["excluded"] == {"duplicate": 1, "ungrounded": 1}
    assert stats["input_tokens"] == 200 and stats["output_tokens"] == 400 and stats["estimated_cost_usd"] > 0
    assert sum(stats["format_distribution"].values()) == 2


def test_generate_stops_at_target_and_excludes_eval_postings() -> None:
    held = load_data()[0]
    reply = json.dumps([{"posting": held["posting"], "expected": held["expected"]}, item(1), item(2), item(3)])
    rows, stats = generate(FakeLLM([reply]), target=2, max_calls=5, seed=1, workers=1)
    assert len(rows) == 2 and stats["excluded"].get("overlaps_eval") == 1 and stats["calls"] == 1


def test_concurrent_batches_stop_after_target_batch() -> None:
    replies = [json.dumps([item(10 * k + j) for j in range(5)]) for k in range(8)]
    rows, stats = generate(FakeLLM(replies), target=12, max_calls=8, seed=1, workers=4)
    assert len(rows) == 12 and stats["calls"] == 4 and len({r["posting"] for r in rows}) == 12


def test_cells_are_reproducible() -> None:
    assert pick_cells(30, 7) == pick_cells(30, 7) and pick_cells(30, 7) != pick_cells(30, 8)
    assert len(set(build_grid())) == len(build_grid())


def test_subset_is_deterministic_and_nested() -> None:
    rows = [{"id": f"G{i:04d}"} for i in range(100)]
    a, b = subset(rows, 20, 42), subset(list(reversed(rows)), 20, 42)
    assert a == b and len(a) == 20 and a == sorted(a, key=lambda r: r["id"])
    assert subset(rows, 20, 42) != subset(rows, 20, 43)
    assert subset(rows, None) == rows and len(subset(rows, 500)) == 100


def test_audit_pass_rate_and_errors() -> None:
    rows = [{"id": f"G{i}", **item(i)} for i in range(4)]
    llm = FakeLLM(['{"verdict": "pass", "reason": "ok"}', '{"verdict": "fail", "reason": "구간 오류"}', "깨짐", '{"verdict": "pass"}'])
    result = audit(llm, rows)
    assert (result["judged"], result["errors"], result["passed"]) == (3, 1, 2)
    assert result["pass_rate"] == 0.6667 and result["failed"] == [{"id": "G1", "reason": "구간 오류"}]
    assert len(sample_rows(rows, 2, 1)) == 2 and sample_rows(rows, 2, 1) == sample_rows(rows, 2, 1)


def test_parse_verdict_recovers_truncated_and_fenced() -> None:
    assert parse_verdict('```json\n{"verdict": "pass", "reason": "ok"}\n```') == (True, "ok")
    assert parse_verdict('{"verdict": "fail", "reason": "우대를 필수에 넣') == (False, "우대를 필수에 넣")
    assert parse_verdict('{"verdict": "pass"') == (True, "")
    assert parse_verdict("판정 불가") is None
