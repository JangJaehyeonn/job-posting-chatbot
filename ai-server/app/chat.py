"""질문 의도에 따라 상담원 이관·공고 분석·사기 경고·공고 검색·지식 답변을 고른다."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

from app.alio import ATTRIBUTION as ALIO_ATTRIBUTION
from app.extractor import EXTRACT_PROMPT, merge, needs_llm, parse_json_output
from app.llm import Answerer
from app.matcher import extract_skills, format_rows, match
from app.models import ChatResponse, Posting, PostingSections, RiskSignal, Source
from app.posting_parser import looks_like_posting, parse_posting
from app.rag import BigramBM25Retriever, load_knowledge_nodes
from app.risk import detect_risks
from app.saramin import JobSource, QuotaExceeded

# "사람인"(사이트 이름)은 사람 상담 요청이 아니다
_HANDOFF = re.compile(r"(사람(?!인)|상담원|상담사|담당자).{0,6}(연결|이랑|하고|대화|상담|통화)|직접\s*물어|봇\s*말고")
_SEARCH_NOUN = re.compile(r"(공고|채용|뽑는|뽑아|모집|자리|일자리|구인)")
_LOCATION = re.compile(r"(판교|성남|분당|수원|강남|송파|서초|강동|서울|경기|화성)")
_ADVICE_CUE = re.compile(
    r"(얼마|뭐야|무엇|차이|어떻게|해도\s*돼|될까|할까|해야\s*(하|돼|될)|결정해|되나|의미|괜찮|정상|떨어|보통|왜|어때|뭐\s*하는|알\s*수"
    r"|예상\s*연봉|(연봉|급여|월급).{0,12}(숫자|예상|추정|찍|대충))"
)
_MATCH_CUE = re.compile(r"(내\s*(경험|이력|스펙)|지원\s*가능|맞[아는]|충족)")
_STOP = {
    "공고",
    "채용",
    "뭐",
    "있어",
    "있나",
    "알려줘",
    "찾아줘",
    "추천",
    "좀",
    "보여줘",
    "어디",
    "신입",
    "회사",
    "자리",
    "있을까",
    "있니",
    "관련",
    "뽑는",
    "곳",
    "있는",
    "임박한",
    "마감",
    "에",
    "도",
}
# 지식 답변을 할 만큼 근거가 맞는지 가르는 BM25 점수 하한 (eval로 조정)
MIN_KNOWLEDGE_SCORE = 3.0


def extract_keywords(message: str) -> str:
    """검색어로 쓸 단어만 남긴다."""
    tokens = re.findall(r"[0-9A-Za-z가-힣+#.]+", message)
    kept: list[str] = []
    for tok in tokens:
        base = re.sub(r"(에서|으로|에|의|은|는|이|가|을|를|도|만|요)$", "", tok)
        if base and base not in _STOP and len(base) > 1:
            kept.append(base)
    return " ".join(kept)


def _format_posting(p: Posting) -> str:
    meta = [x for x in [p.location, p.experience, p.job_type, p.salary or "연봉 공고에 없음", p.expires_at and f"마감 {p.expires_at}"] if x]
    line = f"• {p.company} — {p.title}\n  " + " · ".join(meta)
    summary = _qualification_summary(p.qualifications)
    if summary:
        line += f"\n  응시자격: {summary}"
    return line


_HEADER_LINE = re.compile(r"^[\[<(【□○◎■●※]*\s*[^\]>)】]{0,14}[\]>)】]?\s*:?$")


def _qualification_summary(text: str) -> str:
    """응시자격 본문에서 '<공통자격>', '[객실관리]' 같은 제목 줄을 건너뛰고 내용이 있는 첫 줄을 고른다."""
    for raw in text.splitlines():
        line = raw.strip(" \t○·-*□◎■●")
        if len(line) < 8 or _HEADER_LINE.match(line):
            continue
        return line if len(line) <= 80 else line[:79] + "…"
    return ""


@dataclass
class ChatBot:
    source: JobSource
    answerer: Answerer = field(default_factory=Answerer)
    retriever: BigramBM25Retriever = field(default_factory=lambda: BigramBM25Retriever(load_knowledge_nodes()))

    def handle(self, message: str) -> ChatResponse:
        text = message.strip()
        if _HANDOFF.search(text):
            return ChatResponse(answer="상담원에게 대화를 넘길게요. 답변이 준비되면 이 창으로 알려드립니다.", intent="handoff", handoff_suggested=True)
        if looks_like_posting(text):
            return self._analyze(text)
        risks = detect_risks(text)
        if risks:
            return self._risk(text, risks)
        if (_SEARCH_NOUN.search(text) or _LOCATION.search(text)) and not _ADVICE_CUE.search(text):
            return self._search(text)
        return self._knowledge(text)

    def _analyze(self, text: str) -> ChatResponse:
        sec = self._parse(text)
        risks = detect_risks(text)
        lines = ["붙여 주신 공고를 나눠 봤어요."]
        if sec.duties:
            lines.append("\n[주요 업무]\n" + "\n".join(f"• {d}" for d in sec.duties[:5]))
        lines.append("\n[필수 요건]\n" + ("\n".join(f"• {r}" for r in sec.required) or "• 공고에서 찾지 못했어요"))
        lines.append("\n[우대 사항] (없어도 지원 가능)\n" + ("\n".join(f"• {r}" for r in sec.preferred) or "• 없음"))
        lines.append("\n[연봉] " + ("공고에 금액이 있어요." if sec.salary_mentioned else "공고에 금액이 없어요. 면접 단계에서 확인이 필요해요."))
        skills = extract_skills(text)
        if _MATCH_CUE.search(text) and skills and (sec.required or sec.preferred):
            rows = match(sec.required, "필수", skills) + match(sec.preferred, "우대", skills)
            table = format_rows(rows)
            lines.append("\n[내 경험과 대조]\n" + table)
            if self.answerer.llm is not None:
                question = "아래 대조 결과를 지원자에게 3문장 이내로 설명해 줘. 판정은 바꾸지 말고, 지원 결정은 내리지 마."
                note = self.answerer.answer(question, [NodeWithScore(node=TextNode(text=table), score=1.0)])
                lines.append(note)
            lines.append("※ 지원 여부는 직접 판단해 주세요. 🔍는 경험은 있지만 수준(설계·연차)을 공고 기준으로 확인해야 하는 항목이에요.")
        if risks:
            lines.append("\n⚠ 주의: " + ", ".join(f"{r.kind}('{r.evidence}')" for r in risks) + " 문구가 있어요. 지원 전에 회사 정보를 꼭 확인하세요.")
        return ChatResponse(answer="\n".join(lines), intent="analyze_posting", risks=risks)

    def _parse(self, text: str) -> PostingSections:
        """규칙 파서로 나누고, 못 읽으면 LLM 추출로 넘긴다. LLM이 없거나 실패하면 규칙 결과를 쓴다."""
        sec = parse_posting(text)
        if not needs_llm(sec, text):
            return sec
        raw = self.answerer.complete_guarded("posting-extract", EXTRACT_PROMPT.format(posting=text))
        if raw is None:
            return sec
        extracted = parse_json_output(raw)
        if extracted is None or not (extracted["required"] or extracted["preferred"]):
            self.answerer.failures += 1  # 응답은 받았지만 못 읽음: 조용히 넘기지 않는다
            return sec
        return merge(sec, extracted)

    def _risk(self, text: str, risks: list[RiskSignal]) -> ChatResponse:
        warn = "⚠ 사기 공고에서 자주 보이는 신호가 있어요: " + ", ".join(f"{r.kind}('{r.evidence}')" for r in risks) + "."
        nodes = self.retriever.retrieve(QueryBundle("사기 허위 공고 위험 신호 확인 방법 " + text))
        body = self.answerer.answer(text, nodes) if nodes else ""
        return ChatResponse(answer=f"{warn}\n\n{body}".strip(), intent="risk_check", risks=risks, sources=_sources(nodes))

    def _search(self, text: str) -> ChatResponse:
        keywords = extract_keywords(text)
        try:
            postings = self.source.search(keywords, count=10)
        except QuotaExceeded as exc:
            return ChatResponse(answer=f"{exc} 내일 다시 시도해 주세요.", intent="search", handoff_suggested=True)
        if "신입" in text:
            # 검색어에서는 '신입'을 빼고 찾으므로(사람인 검색 품질), 경력만 뽑는 공고는 여기서 거른다.
            postings = [p for p in postings if not (p.experience and "경력" in p.experience and "신입" not in p.experience)]
        postings = postings[:5]
        if not postings:
            return ChatResponse(answer=f"'{keywords or text}'에 맞는 공고를 찾지 못했어요. 직무나 지역을 바꿔서 물어봐 주세요.", intent="search")
        note = "\n\n※ 지금은 샘플 데이터입니다(실제 공고 아님)." if any(p.sample for p in postings) else ""
        if any(p.provider == "alio" for p in postings):
            note += f"\n\n출처: {ALIO_ATTRIBUTION}"
        answer = f"'{keywords}' 관련 공고 {len(postings)}건이에요.\n\n" + "\n".join(_format_posting(p) for p in postings) + note
        return ChatResponse(
            answer=answer,
            intent="search",
            sources=[Source(title=f"{p.company} {p.title}", url=p.url) for p in postings],
            attribution=_attribution(postings),
        )

    def _knowledge(self, text: str) -> ChatResponse:
        nodes = self.retriever.retrieve(QueryBundle(text))
        if not nodes or (nodes[0].score or 0) < MIN_KNOWLEDGE_SCORE:
            return ChatResponse(
                answer="제가 가진 자료로는 정확히 답하기 어려워요. 공고 본문을 붙여 주시거나 '상담원 연결'을 눌러 주세요.",
                intent="fallback",
                handoff_suggested=True,
            )
        return ChatResponse(answer=self.answerer.answer(text, nodes), intent="knowledge", sources=_sources(nodes))


SARAMIN_ATTRIBUTION = "Powered by 취업 사람인 (https://www.saramin.co.kr)"


def _attribution(postings: list[Posting]) -> str:
    """답변에 들어간 공고의 출처 표기. 샘플 데이터는 실제 출처가 없으므로 비운다."""
    labels = {"saramin": SARAMIN_ATTRIBUTION, "alio": ALIO_ATTRIBUTION}
    providers = sorted({p.provider for p in postings if not p.sample})
    return " · ".join(labels[pr] for pr in providers if pr in labels)


def _sources(nodes: list[NodeWithScore]) -> list[Source]:
    return [Source(title=f"{n.node.metadata.get('doc', '')} · {n.node.metadata.get('section', '')}", url="") for n in nodes]


def handle(message: str, source: JobSource) -> ChatResponse:
    """하위 호환용: LLM 없이 한 번 답한다."""
    return ChatBot(source=source).handle(message)
