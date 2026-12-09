"""사기·허위 공고 위험 신호 탐지.

근거: 한국직업정보협회 2026년 4월 거짓 구인광고 모니터링에서 '고수익' 계열 키워드(33%)와
외부 메신저 유도(21.3%)가 가장 많았다.
"""

from __future__ import annotations

import re

from app.models import RiskSignal

_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("고수익 강조", re.compile(r"(고수익|고소득|고액|고급여|일당\s*\d{2,}\s*만|월\s*[5-9]\d{2}\s*만)")),
    ("외부 메신저 유도", re.compile(r"(텔레그램|telegram|오픈\s*채팅|오픈톡|카톡\s*(아이디|ID)|라인\s*아이디|인스타\s*DM)", re.I)),
    ("선입금·금전 요구", re.compile(r"(선입금|보증금|교육비\s*(선납|입금)|가입비|장비\s*구매\s*후)")),
    ("계좌·명의 요구", re.compile(r"(통장\s*(대여|양도)|체크카드\s*(전달|보내)|명의\s*(대여|빌려))")),
    (
        "개인정보 선요구",
        re.compile(
            r"(면접\s*전|채용\s*전|먼저|미리).{0,20}(신분증|주민등록|통장|가족관계)\S{0,3}\s*(사본|사진|번호)"
            r"|(신분증|주민등록|통장)\S{0,3}\s*(사본|사진|번호).{0,15}(먼저|미리)"
        ),
    ),
    ("해외 고수익 알선", re.compile(r"(캄보디아|해외\s*(고수익|취업\s*알선)).{0,20}(고수익|숙소\s*제공|항공권)")),
]


def detect_risks(text: str) -> list[RiskSignal]:
    """본문에서 위험 신호를 찾아 근거 문구와 함께 돌려준다."""
    found: list[RiskSignal] = []
    for kind, pattern in _RULES:
        m = pattern.search(text)
        if m:
            found.append(RiskSignal(kind=kind, evidence=m.group(0)))
    return found
