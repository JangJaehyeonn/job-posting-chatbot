"""지식 문서 근거 검색 (LlamaIndex 리트리버).

한국어는 조사가 붙어 단어 단위 검색이 잘 안 맞는다. 그래서 글자 2-gram BM25로 점수를 매긴다.
임베딩 모델 없이 CI에서도 돌아가며, 벡터 검색(pgvector)은 WBS 3.4에서 하이브리드로 붙인다.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"

_STOP_GRAMS = {"공고", "채용", "있어", "해도", "돼요", "되나", "뭐야", "어떻", "하나"}


def char_bigrams(text: str) -> list[str]:
    """공백·기호를 지우고 한국어/영문 2글자 조각으로 나눈다."""
    grams: list[str] = []
    for word in re.findall(r"[0-9A-Za-z가-힣]+", text.lower()):
        if len(word) == 1:
            continue
        grams.extend(word[i : i + 2] for i in range(len(word) - 1))
    return [g for g in grams if g not in _STOP_GRAMS]


def load_knowledge_nodes(directory: Path = KNOWLEDGE_DIR) -> list[TextNode]:
    """마크다운을 '## 소제목' 단위 노드로 나눈다. 노드 순서는 파일 이름 순으로 고정한다."""
    nodes: list[TextNode] = []
    for path in sorted(directory.glob("*.md")):
        doc_title = ""
        sections: list[tuple[str, list[str]]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                doc_title = line[2:].strip()
            elif line.startswith("## "):
                sections.append((line[3:].strip(), []))
            elif sections:
                sections[-1][1].append(line)
        for section, lines in sections:
            body = "\n".join(lines).strip()
            if body:
                nodes.append(
                    TextNode(
                        id_=f"{path.stem}#{len(nodes)}",
                        text=f"{section}\n{body}",
                        metadata={"source": path.name, "doc": doc_title, "section": section},
                    )
                )
    return nodes


class BigramBM25Retriever(BaseRetriever):
    """글자 2-gram BM25 리트리버."""

    def __init__(self, nodes: list[TextNode], top_k: int = 3, k1: float = 1.5, b: float = 0.75, min_relative: float = 0.35) -> None:
        super().__init__()
        # 1위 점수의 이 비율보다 낮은 근거는 버린다. 관계없는 근거가 LLM 답변에 섞이는 것을 막는다.
        self._min_relative = min_relative
        self._nodes = nodes
        self._top_k = top_k
        self._k1 = k1
        self._b = b
        self._docs = [Counter(char_bigrams(n.text)) for n in nodes]
        self._lens = [sum(d.values()) for d in self._docs]
        self._avg = sum(self._lens) / max(len(self._lens), 1)
        df: Counter[str] = Counter()
        for d in self._docs:
            df.update(d.keys())
        n = len(nodes)
        self._idf = {g: math.log(1 + (n - c + 0.5) / (c + 0.5)) for g, c in df.items()}

    def score(self, query: str) -> list[tuple[float, int]]:
        q = Counter(char_bigrams(query))
        out: list[tuple[float, int]] = []
        for i, (doc, length) in enumerate(zip(self._docs, self._lens, strict=True)):
            s = 0.0
            for g in q:
                tf = doc.get(g, 0)
                if tf:
                    s += self._idf[g] * tf * (self._k1 + 1) / (tf + self._k1 * (1 - self._b + self._b * length / self._avg))
            out.append((s, i))
        out.sort(key=lambda x: (-x[0], x[1]))
        return out

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        ranked = self.score(query_bundle.query_str)
        if not ranked or ranked[0][0] <= 0:
            return []
        floor = ranked[0][0] * self._min_relative
        return [NodeWithScore(node=self._nodes[i], score=s) for s, i in ranked[: self._top_k] if s > 0 and s >= floor]
