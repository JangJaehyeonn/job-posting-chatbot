"""환경 변수 설정."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    saramin_access_key: str | None
    cache_ttl_seconds: int
    daily_call_limit: int
    data_go_kr_service_key: str | None = None
    alio_daily_limit: int = 900

    @property
    def use_mock(self) -> bool:
        return not self.saramin_access_key and not self.data_go_kr_service_key


def load_settings() -> Settings:
    """환경 변수에서 설정을 읽는다. 공고 API 키가 하나도 없으면 샘플 데이터 모드."""
    return Settings(
        saramin_access_key=os.environ.get("SARAMIN_ACCESS_KEY") or None,
        cache_ttl_seconds=int(os.environ.get("CACHE_TTL_SECONDS", "21600")),
        # 사람인 API 한도는 하루 500건. 여유를 두고 450건에서 멈춘다.
        daily_call_limit=int(os.environ.get("SARAMIN_DAILY_LIMIT", "450")),
        data_go_kr_service_key=os.environ.get("DATA_GO_KR_SERVICE_KEY") or None,
        # 공공기관 채용정보 API 개발계정 한도는 하루 1,000건. 여유를 두고 900건에서 멈춘다.
        alio_daily_limit=int(os.environ.get("ALIO_DAILY_LIMIT", "900")),
    )
