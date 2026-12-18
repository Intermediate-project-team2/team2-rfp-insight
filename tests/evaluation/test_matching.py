"""가상 청크에서 문서 중복 제거, 인용 매칭, 근거 그룹 완성 순위를 검증한다."""

import pytest

from evaluation.chunk_lookup import ChunkLookup
from evaluation.dataset import Case, Citation, Group, Label, SearchInput
from evaluation.matching import match_results
from evaluation.metrics import document_hit_at_k, evidence_recall_at_k, evidence_rr_at_k
from src.retrieval.contract import RetrievedChunk


def example(quotes, mode="all", page=None):
    groups = [Group(group_id="G1", description="근거", evidence_indices=list(range(len(quotes))),
                    match_type=mode)]
    label = Label(evaluation_mode="standard", relevant_doc_ids=["R075"], evidence_groups=groups,
                  filters={}, filter_source=None, standalone_question=None, retrieval_tags=[])
    citations = [Citation(doc_id="R075", quote=q, page=page) for q in quotes]
    return Case("Q", "single_document", SearchInput("질문", [], {}), citations, label)


def chunk(i, body, start=0, doc="R006", **extra):
    return dict(chunk_id=f"{doc}#{i:04}", doc_id=doc, method="structure_v2",
                text="[사업명]\n" + body, pages=[1], spans=[["", 1, start, start + len(body)]],
                duplicate_doc_ids=["R075"] if doc == "R006" else [], **extra)


def run(case, rows, **kwargs):
    hits = [RetrievedChunk(chunk_id=r["chunk_id"], doc_id=r["doc_id"], text=r["text"],
                           page_start=min(r["pages"]), page_end=max(r["pages"]), score=0.7)
            for r in rows]
    return match_results(case, hits, ChunkLookup(rows), **kwargs)


@pytest.mark.parametrize("mode, expected", [("all", 4), ("any", 2)])
def test_groups_and_document_order(mode, expected):
    rows = [chunk(0, "예산 기간", doc="R001"), chunk(1, "예\n 산"),
            chunk(2, "예산"), chunk(3, "기간")]
    result = run(example(["예산", "기간"], mode), rows)
    assert result.citation_ranks == {0: 2, 1: 4}
    assert result.evidence_ranks == {"G1": expected}
    assert result.document_ranks == ["R001", "R006"]
    assert document_hit_at_k(result.document_ranks, result.relevant_doc_ids, 2) == 1
    assert evidence_rr_at_k(result.evidence_ranks, 5) == 1 / expected
    assert run(example(["기간"]), rows, document_candidates=1).document_ranks == ["R001"]


def test_missing_and_multiple_evidence():
    case = example(["기간", "예산", "누락"])
    case.label.evidence_groups = [
        Group(group_id=str(i), description="항목", evidence_indices=[i], match_type="all")
        for i in range(3)]
    result = run(case, [chunk(0, "기간 및 예산")])
    assert result.evidence_ranks == {"0": 1, "1": 1, "2": None}
    assert result.missing_groups == ["2"]
    assert evidence_recall_at_k(result.evidence_ranks, 1) == 2 / 3


def test_page_and_header():
    row = chunk(0, "본문", also_pages=[3], also_spans=[["", 3, 0, 2]])
    assert run(example(["본문"], page=3), [row]).citation_ranks[0] == 1
    assert run(example(["본문"], page=2), [row]).missing_groups == ["G1"]
    assert run(example(["사업명"]), [row]).missing_groups == ["G1"]
    row.update(pages=[1, 4], spans=[["", 1, 0, 1], ["", 4, 0, 1]])
    assert run(example(["본문"], page=1), [row]).review
    assert run(example(["본문"], page=2), [row]).missing_groups == ["G1"]


def test_empty_and_incomplete():
    case = example(["기간", "예산"])
    assert run(case, [chunk(0, "기간")]).missing_groups == ["G1"]
    result = match_results(case, [], ChunkLookup([chunk(0, "기간")]))
    assert result.document_ranks == []
    assert result.missing_groups == ["G1"]


def test_span_union_in_original_coordinates():
    pages = {"R006": {1: "앞  예산\n 30원"}}
    case = example(["예산30원"])
    rows = [chunk(0, "예산", 3), chunk(1, "0원", 8), chunk(2, "30", 7)]
    assert run(case, rows[:2], source_pages=pages).missing_groups == ["G1"]
    assert run(case, rows, source_pages=pages).citation_ranks[0] == 3


def test_alternate_spans_and_ambiguous_quote():
    pages = {"R006": {1: "예산", 3: "예산"}}
    row = chunk(0, "예산", also_pages=[3], also_spans=[["", 3, 0, 2]])
    assert run(example(["예산"], page=3), [row], source_pages=pages).citation_ranks[0] == 1
    for quote in ["예산", "기간"]:
        result = run(example([quote]), [row], source_pages=pages)
        assert result.review[0]
        assert result.missing_groups == ["G1"]


def test_first_complete_rank_with_repeated_header():
    from evaluation.scoring import score_question

    result = run(example(["헤더", "값"]), [
        chunk(0, "헤더"), chunk(1, "헤더"), chunk(2, "헤더 값"),
    ])
    assert result.citation_ranks == {0: 1, 1: 3}
    assert score_question("Q", result, 2).evidence_hit == 0
    assert score_question("Q", result, 3).evidence_rr == 1 / 3
