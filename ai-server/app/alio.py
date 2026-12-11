"""공공기관 채용정보(잡알리오) 오픈 API 클라이언트.

공공데이터포털 '재정경제부_공공기관 채용정보 조회서비스'를 쓴다. 이 API는 키워드 검색이 없어서,
진행 중인 공고 전체(수백 건)를 페이지 단위로 받아 캐시해 두고 검색은 그 안에서 한다.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import unquote

import httpx

from app.models import Posting
from app.saramin import DailyQuota, TTLCache

log = logging.getLogger(__name__)

API_URL = "https://apis.data.go.kr/1051000/recruitment"
ATTRIBUTION = "공공기관 채용정보: 공공데이터포털(재정경제부 공공기관 채용정보 조회서비스)"
PAGE_SIZE = 100
MAX_PAGES = 20  # 진행 중 공고는 보통 500~600건. 비정상 응답에도 호출이 끝없이 늘지 않게 막는다.
_SNAPSHOT_KEY = "__ongoing__"
MAX_NCS_FOR_ROLE_MATCH = 2

# 공공기관 공고는 'NCS 직무분야·근무지역' 이름으로 분류돼 있어서, 사용자가 쓰는 말과 이어 준다.
# 직무어는 공고 제목과 NCS 분야에서만 찾는다. 본문·기관명까지 보면 "한국체육산업개발", 본문 속 "데이터" 같은 엉뚱한 공고가 섞인다.
_IT = r"정보통신|전산|(?<![가-힣])개발|소프트웨어|SW|IT|시스템|정보보호|보안"
_ROLE: dict[str, str] = {
    "개발": _IT,
    "개발자": _IT,
    "백엔드": _IT,
    "프론트엔드": _IT,
    "it": _IT,
    "전산": r"정보통신|전산",
    "전산직": r"정보통신|전산",
    "소프트웨어": r"정보통신|소프트웨어|SW",
    "데이터": r"(?<![가-힣])데이터|빅데이터|정보통신",
    "ai": r"(?<![A-Za-z])AI(?![A-Za-z])|인공지능",
    "인공지능": r"(?<![A-Za-z])AI(?![A-Za-z])|인공지능",
}
_REGION: dict[str, str] = {
    "성남": "경기",
    "판교": "경기",
    "분당": "경기",
    "수원": "경기",
    "화성": "경기",
    "강남": "서울",
    "송파": "서울",
    "서초": "서울",
    "강동": "서울",
}


def normalize_key(key: str) -> str:
    """포털이 주는 두 가지 키(Encoding·Decoding) 중 무엇을 넣어도 원래 키로 맞춘다."""
    key = key.strip()
    return unquote(key) if "%" in key else key


def _date(ymd: str | None) -> str:
    ymd = (ymd or "").strip()
    return f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}" if re.fullmatch(r"\d{8}", ymd) else ymd


def _url(raw: dict[str, Any]) -> str:
    src = str(raw.get("srcUrl") or "").strip()
    if src and not src.startswith(("http://", "https://")):
        src = "https://" + src
    return src or "https://job.alio.go.kr/recruit.do"


def _split(value: Any) -> list[str]:
    return [x.strip() for x in str(value or "").split(",") if x.strip()]


def parse_recruit(raw: dict[str, Any]) -> Posting:
    """API 응답 한 건을 Posting으로 바꾼다. 연봉 항목은 API에 없으므로 비워 둔다."""
    return Posting(
        id=f"alio-{raw.get('recrutPblntSn', '')}",
        title=str(raw.get("recrutPbancTtl") or ""),
        company=str(raw.get("instNm") or ""),
        url=_url(raw),
        location=", ".join(_split(raw.get("workRgnNmLst"))),
        job_type=", ".join(_split(raw.get("hireTypeNmLst"))),
        experience=str(raw.get("recrutSeNm") or ""),
        education=", ".join(_split(raw.get("acbgCondNmLst"))),
        keywords=_split(raw.get("ncsCdNmLst")),
        expires_at=_date(raw.get("pbancEndYmd")),
        active=raw.get("ongoingYn") != "N",
        provider="alio",
        qualifications=str(raw.get("aplyQlfcCn") or "").replace("\r\n", "\n").strip(),
        preferred=str(raw.get("prefCn") or "").replace("\r\n", "\n").strip(),
    )


def _match(term: str, p: Posting) -> int:
    """검색어 하나가 공고에 맞으면 점수(제목에서 맞으면 2, 다른 항목이면 1), 아니면 0."""
    if term in _ROLE:
        pattern = re.compile(_ROLE[term], re.IGNORECASE)
        if pattern.search(p.title):
            return 2
        # 여러 직무를 한꺼번에 뽑는 통합 공고는 NCS 분야가 많아 거의 모든 검색에 걸린다. 분야가 적은 공고만 분야로 인정한다.
        narrow = len(p.keywords) <= MAX_NCS_FOR_ROLE_MATCH
        return 1 if narrow and any(pattern.search(k) for k in p.keywords) else 0
    if term in _REGION:
        return 1 if _REGION[term] in p.location else 0
    if term in p.title.lower():
        return 2
    other = " ".join([p.company, p.location, p.job_type, p.experience, p.education, *p.keywords]).lower()
    return 1 if term in other else 0


def filter_postings(postings: list[Posting], keywords: str, count: int) -> list[Posting]:
    """모든 검색어가 맞는 공고만 남긴다. 제목에서 맞은 공고 먼저, 같으면 마감이 가까운 순·id 순 (결과가 늘 같다)."""
    terms = [t for t in keywords.lower().split() if t]
    scored: list[tuple[int, str, str, Posting]] = []
    for p in postings:
        scores = [_match(t, p) for t in terms]
        if all(scores):
            scored.append((-sum(scores), p.expires_at or "9999", p.id, p))
    scored.sort(key=lambda x: x[:3])
    return [x[3] for x in scored[:count]]


class AlioClient:
    """진행 중 공고 전체를 받아 캐시하고 그 안에서 검색한다. 캐시가 살아 있으면 API를 부르지 않는다."""

    def __init__(self, service_key: str, cache: TTLCache, quota: DailyQuota, http: httpx.Client | None = None) -> None:
        self._key = normalize_key(service_key)
        self._cache = cache
        self._quota = quota
        self._http = http or httpx.Client(timeout=15)

    def _fetch_page(self, page: int) -> dict[str, Any]:
        self._quota.take()
        resp = self._http.get(
            f"{API_URL}/list",
            params={
                "serviceKey": self._key,
                "resultType": "json",
                "ongoingYn": "Y",
                "pageNo": page,
                "numOfRows": PAGE_SIZE,
            },
        )
        resp.raise_for_status()
        body: dict[str, Any] = resp.json()
        if str(body.get("resultCode")) != "200":
            raise RuntimeError(f"공공기관 채용정보 API 오류 {body.get('resultCode')}: {body.get('resultMsg')}")
        return body

    def ongoing(self) -> list[Posting]:
        """진행 중 공고 전체 (캐시)."""
        cached = self._cache.get(_SNAPSHOT_KEY)
        if cached is not None:
            return cached
        first = self._fetch_page(1)
        total = int(first.get("totalCount") or 0)
        raws: list[dict[str, Any]] = list(first.get("result") or [])
        pages = min(MAX_PAGES, -(-total // PAGE_SIZE))
        for page in range(2, pages + 1):
            raws.extend(self._fetch_page(page).get("result") or [])
        postings = [parse_recruit(r) for r in raws]
        log.info("공공기관 채용정보 %d건 갱신 (전체 %d건, %d페이지)", len(postings), total, max(pages, 1))
        self._cache.put(_SNAPSHOT_KEY, postings)
        return postings

    def search(self, keywords: str, count: int = 10) -> list[Posting]:
        return filter_postings(self.ongoing(), keywords, count)
