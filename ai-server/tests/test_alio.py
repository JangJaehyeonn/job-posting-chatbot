"""공공기관 채용정보 클라이언트: 실제 API 응답 형태를 본뜬 고정 데이터로 확인한다."""

import json
from pathlib import Path

import httpx
import pytest

from app.alio import AlioClient, filter_postings, normalize_key, parse_recruit
from app.chat import ChatBot
from app.models import Posting
from app.saramin import DailyQuota, MultiSource, QuotaExceeded, SampleClient, TTLCache

FIX = Path(__file__).parent / "fixtures"


def _client(calls: list[httpx.Request], limit: int = 10, page_size: int = 2) -> AlioClient:
    pages = {1: json.loads((FIX / "alio_list.json").read_text(encoding="utf-8")), 2: json.loads((FIX / "alio_list_p2.json").read_text(encoding="utf-8"))}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return httpx.Response(200, json=pages[int(req.url.params["pageNo"])])

    import app.alio as alio

    alio.PAGE_SIZE = page_size
    return AlioClient("abc%2Bdef%3D%3D", TTLCache(3600), DailyQuota(limit), http=httpx.Client(transport=httpx.MockTransport(handler)))


@pytest.fixture(autouse=True)
def _restore_page_size():
    import app.alio as alio

    saved = alio.PAGE_SIZE
    yield
    alio.PAGE_SIZE = saved


def test_normalize_key_accepts_encoded_and_decoded() -> None:
    assert normalize_key("abc%2Bdef%3D%3D") == "abc+def=="
    assert normalize_key(" abc+def== ") == "abc+def=="


def test_parse_recruit_maps_fields() -> None:
    raw = json.loads((FIX / "alio_list.json").read_text(encoding="utf-8"))["result"][0]
    p = parse_recruit(raw)
    assert p.id == "alio-308016" and p.provider == "alio"
    assert p.company == "주택관리공단(주)" and p.location == "대전, 충남"
    assert p.url == "https://www.kohom.or.kr" and p.expires_at == "2026-12-18"
    assert p.salary == "" and "제한없음" in p.qualifications and "\r" not in p.qualifications


def test_fetches_all_pages_once_then_uses_cache() -> None:
    calls: list[httpx.Request] = []
    c = _client(calls)
    assert len(c.ongoing()) == 3
    assert len(calls) == 2
    assert calls[0].url.params["serviceKey"] == "abc+def=="
    assert calls[0].url.params["ongoingYn"] == "Y"
    c.search("신입")
    c.search("경기")
    assert len(calls) == 2


def test_quota_stops_paging() -> None:
    with pytest.raises(QuotaExceeded):
        _client([], limit=1).ongoing()


def test_search_requires_all_terms_with_aliases() -> None:
    c = _client([])
    assert [p.id for p in c.search("백엔드 신입")] == ["alio-308020"]  # 제목 "전산직(시스템 개발)"
    assert [p.id for p in c.search("성남 개발")] == ["alio-308020"]
    assert c.search("백엔드 부산") == []
    assert [p.id for p in c.search("", count=3)] == ["alio-308030", "alio-308016", "alio-308020"]


def test_filter_is_deterministic() -> None:
    ps = [Posting(id=f"alio-{i}", title="t", company="c", url="u", expires_at="2026-12-20", provider="alio") for i in (3, 1, 2)]
    assert [p.id for p in filter_postings(ps, "", 10)] == ["alio-1", "alio-2", "alio-3"]


class _Boom:
    def search(self, keywords: str, count: int = 10) -> list[Posting]:
        raise RuntimeError("down")


def test_multisource_survives_one_failure_and_interleaves() -> None:
    sample = SampleClient()
    multi = MultiSource([_Boom(), sample, _client([])])
    got = multi.search("", count=4)
    assert {p.provider for p in got} == {"saramin", "alio"}
    with pytest.raises(RuntimeError):
        MultiSource([_Boom()]).search("x")


def test_search_answer_shows_qualification_and_attribution() -> None:
    bot = ChatBot(source=MultiSource([_client([])]))
    resp = bot.handle("성남 개발 신입 공고 찾아줘")
    assert resp.intent == "search"
    assert "가상정보원" in resp.answer and "응시자격: 정보처리기사" in resp.answer
    assert "공공데이터포털" in resp.answer and "연봉 공고에 없음" in resp.answer
    assert resp.attribution.startswith("공공기관 채용정보") and "사람인" not in resp.attribution


def _p(pid: str, title: str, company: str = "가상기관", ncs: tuple[str, ...] = (), loc: str = "서울", qual: str = "") -> Posting:
    return Posting(id=pid, title=title, company=company, url="u", location=loc, keywords=list(ncs), qualifications=qual, provider="alio")


def test_role_terms_ignore_institution_names_and_body() -> None:
    ps = [
        _p("a", "한국체육산업개발(주) 지원직 채용공고", company="한국체육산업개발(주)", ncs=("이용.숙박",)),
        _p("b", "계약직 연구원(소아청소년과) 채용", ncs=("보건.의료",), qual="데이터 분석 가능자"),
        _p("c", "전산직(시스템 개발) 채용", ncs=("정보통신",)),
        _p("d", "행정직 채용", ncs=("정보통신", "경영.회계.사무")),
    ]
    assert [p.id for p in filter_postings(ps, "개발", 10)] == ["c"]
    assert filter_postings(ps, "데이터", 10) == []


def test_qualification_summary_skips_header_lines() -> None:
    from app.chat import _qualification_summary

    assert _qualification_summary("<공통자격>\n○ (연령) 60세 미만인 사람") == "(연령) 60세 미만인 사람"
    assert _qualification_summary("공통\n[필수] 정보처리기사 소지자") == "[필수] 정보처리기사 소지자"
    assert _qualification_summary("[객실관리]") == ""


def test_role_terms_match_title_only_and_english_as_words() -> None:
    ps = [
        _p("ncs", "현장작업원 모집공고", ncs=("정보통신",)),
        _p("en", "Recruitment Announcement for Senior Researcher Positions"),
        _p("hr", "[인재개발원] 공무직 채용"),
        _p("it", "IT 운영 계약직 채용"),
        _p("ai", "AI 체험형 청년인턴"),
    ]
    assert [p.id for p in filter_postings(ps, "개발", 10)] == ["it"]
    assert [p.id for p in filter_postings(ps, "ai", 10)] == ["ai"]


def test_newcomer_request_drops_experienced_only() -> None:
    ps = [_p("old", "전산직 채용", ncs=("정보통신",)), _p("new", "전산직 신입 채용", ncs=("정보통신",))]
    ps[0].experience, ps[1].experience = "경력", "신입+경력"

    class Fixed:
        def search(self, keywords: str, count: int = 10) -> list[Posting]:
            return ps

    resp = ChatBot(source=Fixed()).handle("전산직 신입 공고 찾아줘")
    assert "전산직 신입 채용" in resp.answer and "• 가상기관 — 전산직 채용\n" not in resp.answer
