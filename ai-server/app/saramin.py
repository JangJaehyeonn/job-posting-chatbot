"""사람인 채용공고 API 클라이언트 (캐시·일일 한도 포함)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Protocol

import httpx

from app.models import Posting

API_URL = "https://oapi.saramin.co.kr/job-search"
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "sample_postings.json"


class QuotaExceeded(Exception):
    """오늘 호출 한도를 다 썼다."""


class JobSource(Protocol):
    def search(self, keywords: str, count: int = 10) -> list[Posting]: ...


class TTLCache:
    """검색어별 결과를 일정 시간 보관한다. API 한도를 아끼는 핵심 장치."""

    def __init__(self, ttl_seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._items: dict[str, tuple[float, list[Posting]]] = {}

    def get(self, key: str) -> list[Posting] | None:
        hit = self._items.get(key)
        if hit is None:
            return None
        stored_at, value = hit
        if self._clock() - stored_at > self._ttl:
            del self._items[key]
            return None
        return value

    def put(self, key: str, value: list[Posting]) -> None:
        self._items[key] = (self._clock(), value)


class DailyQuota:
    """날짜가 바뀌면 초기화되는 호출 카운터."""

    def __init__(self, limit: int, today: Callable[[], date] = date.today) -> None:
        self.limit = limit
        self._today = today
        self._day = today()
        self.used = 0

    def take(self) -> None:
        if self._today() != self._day:
            self._day = self._today()
            self.used = 0
        if self.used >= self.limit:
            raise QuotaExceeded(f"오늘 사람인 API 호출 한도({self.limit}건)를 다 썼습니다.")
        self.used += 1


def parse_job(raw: dict[str, Any]) -> Posting:
    """사람인 API 응답의 job 한 건을 Posting으로 바꾼다."""
    position = raw.get("position", {})
    company = raw.get("company", {}).get("detail", {})
    keyword_text = raw.get("keyword", "") or ""
    return Posting(
        id=str(raw.get("id", "")),
        title=position.get("title", ""),
        company=company.get("name", ""),
        url=raw.get("url", ""),
        location=position.get("location", {}).get("name", ""),
        job_type=position.get("job-type", {}).get("name", ""),
        experience=position.get("experience-level", {}).get("name", ""),
        education=position.get("required-education-level", {}).get("name", ""),
        salary=raw.get("salary", {}).get("name", ""),
        keywords=[k.strip() for k in keyword_text.split(",") if k.strip()],
        expires_at=str(raw.get("expiration-date") or raw.get("expiration-timestamp") or ""),
        active=str(raw.get("active", "1")) == "1",
    )


class SaraminClient:
    """실제 사람인 API를 부른다. 같은 검색어는 캐시에서 돌려준다."""

    def __init__(
        self,
        access_key: str,
        cache: TTLCache,
        quota: DailyQuota,
        http: httpx.Client | None = None,
    ) -> None:
        self._key = access_key
        self._cache = cache
        self._quota = quota
        self._http = http or httpx.Client(timeout=10)

    def search(self, keywords: str, count: int = 10) -> list[Posting]:
        cache_key = f"{keywords.strip().lower()}|{count}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        self._quota.take()
        resp = self._http.get(
            API_URL,
            params={"access-key": self._key, "keywords": keywords, "count": count, "sr": "directhire"},
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        jobs = resp.json().get("jobs", {}).get("job", [])
        result = [parse_job(j) for j in jobs]
        self._cache.put(cache_key, result)
        return result


class SampleClient:
    """키가 없을 때 쓰는 샘플 데이터. 실제 공고가 아니다."""

    def __init__(self, path: Path = FIXTURE) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self._postings = [Posting(**p, sample=True) for p in data]

    def search(self, keywords: str, count: int = 10) -> list[Posting]:
        terms = [t for t in keywords.lower().split() if t]
        if not terms:
            return self._postings[:count]
        scored: list[tuple[int, int, Posting]] = []
        for idx, p in enumerate(self._postings):
            haystack = " ".join([p.title, p.company, p.location, *p.keywords]).lower()
            score = sum(1 for t in terms if t in haystack)
            if score:
                scored.append((-score, idx, p))
        scored.sort()
        return [p for _, _, p in scored[:count]]
