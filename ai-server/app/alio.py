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

# 공공기관 공고는 'NCS 직무분야·근무지역' 이름으로 분류돼 있어서, 사용자가 쓰는 말과 이어 준다.
_ALIASES: dict[str, tuple[str, ...]] = {
    "개발": ("정보통신", "전산", "개발"),
    "개발자": ("정보통신", "전산", "개발"),
    "백엔드": ("정보통신", "전산", "개발"),
    "프론트엔드": ("정보통신", "전산", "개발"),
    "it": ("정보통신", "전산"),
    "전산": ("정보통신", "전산"),
    "소프트웨어": ("정보통신", "전산", "소프트웨어"),
    "데이터": ("정보통신", "데이터"),
    "ai": ("정보통신", "인공지능", "ai"),
    "인공지능": ("정보통신", "인공지능"),
    "성남": ("경기",),
    "판교": ("경기",),
    "분당": ("경기",),
    "수원": ("경기",),
    "화성": ("경기",),
    "강남": ("서울",),
    "송파": ("서울",),
    "서초": ("서울",),
    "강동": ("서울",),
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


def _term_matches(term: str, haystack: str) -> bool:
    return any(alt in haystack for alt in (term, *_ALIASES.get(term, ())))


def filter_postings(postings: list[Posting], keywords: str, count: int) -> list[Posting]:
    """모든 검색어가 맞는 공고만 남긴다. 마감이 가까운 순, 같으면 id 순으로 정렬해 결과가 늘 같다."""
    terms = [t for t in keywords.lower().split() if t]
    hits = []
    for p in postings:
        haystack = " ".join([p.title, p.company, p.location, p.job_type, p.experience, *p.keywords, p.qualifications, p.preferred]).lower()
        if all(_term_matches(t, haystack) for t in terms):
            hits.append(p)
    hits.sort(key=lambda p: (p.expires_at or "9999", p.id))
    return hits[:count]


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
