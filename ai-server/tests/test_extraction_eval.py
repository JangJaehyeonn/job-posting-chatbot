"""요건 추출 평가 도구 테스트 (API 키·GPU 없이 돈다)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval" / "finetune"))

from extract_eval import (  # noqa: E402
    FIELDS,
    extract_with_llm,
    extract_with_rule,
    f1,
    load_data,
    parse_json_output,
    prf,
    score,
    score_by_difficulty,
)
from prepare_data import split, to_example  # noqa: E402


class FakeResp:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeLLM:
    def __init__(self, text: str | Exception) -> None:
        self.text = text

    def complete(self, prompt: str) -> FakeResp:
        if isinstance(self.text, Exception):
            raise self.text
        return FakeResp(self.text)


def test_data_is_wellformed() -> None:
    data = load_data()
    assert len(data) >= 20
    assert sum(r["difficulty"] == "easy" for r in data) == 21
    assert sum(r["difficulty"] == "hard" for r in data) >= 25
    assert len({r["id"] for r in data}) == len(data)
    for r in data:
        for k in FIELDS:
            assert r["expected"][k], (r["id"], k)
            for item in r["expected"][k]:
                assert item in r["posting"], (r["id"], item)


def test_perfect_and_empty_scores() -> None:
    data = load_data()
    perfect = {r["id"]: r["expected"] for r in data}
    assert score(data, perfect)["f1"] == 1.0
    result = score(data, {})
    assert result["f1"] == 0.0 and len(result["unparsed"]) == len(data)


def test_item_level_f1() -> None:
    assert prf(["SQL 활용 능력", "sql활용능력", "엉뚱한 항목"], ["SQL 활용 능력", "Python"]) == (1, 2, 2)
    assert f1(1, 2, 2) == 0.5
    assert f1(0, 0, 0) == 1.0 and f1(0, 3, 2) == 0.0


def test_parse_json_output() -> None:
    text = '결과: {"required": ["a"], "preferred": "bad", "duties": ["b", 3]}'
    assert parse_json_output(text) == {"required": ["a"], "preferred": [], "duties": ["b"]}
    assert parse_json_output("JSON 없음") is None
    assert parse_json_output("{깨진") is None


def test_extract_with_llm_failures_are_none() -> None:
    assert extract_with_llm(FakeLLM('{"required": ["x"]}'), "공고") == {"required": ["x"], "preferred": [], "duties": []}
    assert extract_with_llm(FakeLLM("설명만"), "공고") is None
    assert extract_with_llm(FakeLLM(RuntimeError("boom")), "공고") is None


def test_split_is_deterministic_and_disjoint() -> None:
    rows = load_data()
    train, held = split(list(reversed(rows)))
    assert sorted(train + held, key=lambda r: r["id"]) == sorted(rows, key=lambda r: r["id"])
    assert held and not {r["id"] for r in train} & {r["id"] for r in held}
    example = to_example(train[0])
    assert [m["role"] for m in example["messages"]] == ["user", "assistant"]


def test_rule_baseline_is_perfect_on_easy_and_weak_on_hard() -> None:
    data = load_data()
    preds = {r["id"]: extract_with_rule(r["posting"]) for r in data}
    by = score_by_difficulty(data, preds)
    assert by["easy"]["f1"] == 1.0
    assert by["hard"]["f1"] < 0.6


def test_heldout_comes_from_hard_and_spreads_out() -> None:
    rows = load_data()
    train, held = split(rows)
    assert len(held) >= 5 and all(r["difficulty"] == "hard" for r in held)
    ids = sorted(r["id"] for r in rows if r["difficulty"] == "hard")
    positions = [ids.index(r["id"]) for r in held]
    assert max(positions) - min(positions) > len(ids) // 2
    assert len(train) + len(held) == len(rows)
