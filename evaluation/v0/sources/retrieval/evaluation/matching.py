"""검색 순위를 보존하면서 문서 순위와 필수 근거별 최초 확보 순위를 계산한다.

기본은 머리말을 제외한 본문 대조다. 대표 문서별 파싱 원문을 제공하면
인용 위치를 찾아 여러 청크의 원문 범위를 합산한다. 순위는 1부터 시작한다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import unescape
import re
import unicodedata

from src.retrieval.contract import RetrievedChunk

from .chunk_lookup import ChunkLookup, SourceChunk
from .dataset import Case, Group


@dataclass
class MatchResult:
    document_ranks: list[str]
    relevant_doc_ids: set[str]
    citation_ranks: dict[int, int | None]
    evidence_ranks: dict[str, int | None]
    review: dict[int, str]

    @property
    def missing_groups(self) -> list[str]:
        return [key for key, rank in self.evidence_ranks.items() if rank is None]


def _normalize(text: str) -> str:
    return "".join(text.split())


def _v0_visible_text(text: str) -> str:
    """PDF 인용과 청크 표의 표현 차이만 제거한다. 수치의 구두점과 단위는 보존한다."""
    text = unescape(re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE))
    return re.sub(r"[\s|]", "", unicodedata.normalize("NFKC", text))


def _text_rank(quote: str, page: int | None, candidates: list[tuple[int, SourceChunk]], *,
               v0: bool = False):
    normalize = _v0_visible_text if v0 else _normalize
    for rank, chunk in candidates:
        if page is not None and page not in chunk.pages and page not in chunk.also_pages:
            continue
        if quote in normalize(chunk.body):
            # V0 인용의 단일 PDF 쪽 위치는 원문에서 따로 검증한다. 여기서는
            # 해당 쪽을 포함하는 반환 청크가 인용을 담았는지만 평가한다.
            if not v0 and page is not None and len(chunk.pages) > 1:
                return rank, "복수 페이지 청크의 실제 인용 위치 확인 필요"
            return rank, None
    return None, None


def _span_rank(quote: str, page: int | None, candidates: list[tuple[int, SourceChunk]],
               pages: Mapping[int, str]):
    # 정규화된 문자열의 각 문자를 원본 인덱스에 연결해 공백만 있는 틈은 허용한다.
    location = None
    for number, text in pages.items():
        if page is not None and number != page:
            continue
        normalized = _normalize(text)
        start = normalized.find(quote)
        if start < 0:
            continue
        if location is not None or normalized.find(quote, start + 1) >= 0:
            return None, "원문 인용 위치가 여러 곳임"
        offsets = [i for i, char in enumerate(text) if not char.isspace()]
        location = number, set(offsets[start:start + len(quote)])
    if location is None:
        return None, "원문에서 인용을 찾지 못함"

    number, remaining = location
    for rank, chunk in candidates:
        for _, p, start, end in chunk.spans + chunk.also_spans:
            if p == number:
                if end > len(pages[p]):
                    raise ValueError(f"원문 길이를 넘는 span {chunk.chunk_id}")
                remaining.difference_update(range(start, end))
        if not remaining:
            return rank, None
    return None, None


def _group_rank(group: Group, ranks: dict[int, int | None]) -> int | None:
    found = [ranks[i] for i in group.evidence_indices if ranks[i] is not None]
    if group.match_type == "any":
        return min(found, default=None)
    return max(found) if len(found) == len(group.evidence_indices) else None


def match_results(
    case: Case,
    hits: Sequence[RetrievedChunk],
    lookup: ChunkLookup,
    *,
    document_candidates: int = 50,
    source_pages: Mapping[str, Mapping[int, str]] | None = None,
) -> MatchResult:
    """문서 순위만 후보 수로 제한한다. 근거 순위에는 입력 청크 전체를 사용한다.

    source_pages는 대표 doc_id → 1부터 시작하는 페이지 번호 → 원문이다.
    review가 있는 결과는 집계 전 해당 인용을 확인해야 한다.
    """
    if case.exclusion and case.exclusion != "no_answer":
        raise ValueError(f"{case.qid} 평가 제외: {case.exclusion}")
    if document_candidates < 1:
        raise ValueError("문서 후보 수는 양수여야 합니다.")
    chunks = [lookup.resolve(hit) for hit in hits]
    documents = list(dict.fromkeys(c.doc_id for c in chunks[:document_candidates]))
    relevant = {lookup.canonical(doc) for doc in case.label.relevant_doc_ids}
    groups = case.label.evidence_groups
    indices = sorted({i for group in groups for i in group.evidence_indices})
    ranks = {}
    review = {}
    v0 = case.qid.startswith("V0-")
    for i in indices:
        citation = case.evidence[i]
        doc = lookup.canonical(citation.doc_id)
        candidates = [(r, c) for r, c in enumerate(chunks, 1) if c.doc_id == doc]
        if source_pages is None:
            normalize = _v0_visible_text if v0 else _normalize
            rank, reason = _text_rank(normalize(citation.quote), citation.page, candidates, v0=v0)
        else:
            rank, reason = _span_rank(_normalize(citation.quote), citation.page,
                                      candidates, source_pages.get(doc, {}))
        ranks[i] = rank
        if reason:
            review[i] = reason
    evidence = {g.group_id: _group_rank(g, ranks) for g in groups}
    return MatchResult(documents, relevant, ranks, evidence, review)
