"""검색 기법(evaluation/retrieval/techniques/) 테스트. 글은 모두 지어낸 것이다."""

import asyncio
import json
import unicodedata
from dataclasses import replace

import pytest

from evaluation.retrieval.techniques.bm25 import BM25, split_letters
from evaluation.retrieval.techniques.combine import append_new, to_parents
from evaluation.retrieval.techniques.hybrid import HybridRetriever, hybrid_builder
from src.config import ConfigurationError, ParentChildConfig, load_settings
from src.retrieval.contract import RetrievedChunk
from src.vectorstore.documents import structure_documents


# --- 글 자르기 ---


def test_korean_is_split_by_two_letters_and_english_and_numbers_stay_whole():
    assert split_letters("보증금율은 ERP 2027") == ["보증", "증금", "금율", "율은", "erp", "2027"]


def test_one_letter_words_are_kept():
    assert split_letters("총 값") == ["총", "값"]


def test_decomposed_korean_is_split_the_same_way():
    """원본 파일에서 온 글은 겉모습이 같아도 자모가 나뉘어(NFD) 있을 수 있다."""
    assert split_letters(unicodedata.normalize("NFD", "보증금율")) == ["보증", "증금", "금율"]


# --- BM25 ---


def test_rare_word_counts_more_than_a_common_word():
    """세 청크 모두 길이가 같고 한 낱말씩 맞는다. "사업"은 두 청크에, "보증"은 한 청크에만 있다."""
    texts = {"가": "사업 예산", "나": "기간 보증", "다": "사업 장소"}
    assert BM25(texts).search("사업 보증", top_k=3) == ["나", "가", "다"]


def test_word_is_found_even_with_a_different_ending():
    texts = {"가": "사업의 예산은 2억 원이다.", "나": "하자보증금율은 5%이다."}
    assert BM25(texts).search("보증금율", top_k=2) == ["나"]


def test_chunk_repeating_the_word_comes_first():
    texts = {"가": "예산 기간 장소 방법", "나": "예산 예산 예산 방법"}
    assert BM25(texts).search("예산", top_k=2) == ["나", "가"]


def test_shorter_chunk_comes_first_when_the_word_appears_once_in_each():
    texts = {"가": "예산 기간 장소 방법 인력 장비", "나": "예산 기간"}
    assert BM25(texts).search("예산", top_k=2) == ["나", "가"]


def test_chunks_without_a_shared_word_are_left_out():
    assert BM25({"가": "예산 기간", "나": "장소 방법"}).search("예산", top_k=20) == ["가"]


def test_at_most_top_k_are_returned_and_ties_follow_chunk_id():
    texts = {"다": "예산", "가": "예산", "나": "예산"}
    assert BM25(texts).search("예산", top_k=2) == ["가", "나"]


def test_empty_chunks_are_rejected():
    with pytest.raises(ValueError, match="청크가 없습니다"):
        BM25({})


def test_search_can_be_limited_to_some_chunks_before_the_cut():
    bm25 = BM25({"a": "보증금율 보증금율", "b": "보증금율", "c": "사업기간"})
    # 1개만 찾을 때 a를 먼저 고른 뒤 버리면 아무것도 남지 않는다
    assert bm25.search("보증금율", top_k=1, keep=lambda chunk_id: chunk_id != "a") == ["b"]


# --- parent로 바꾸고 붙이기 ---


def test_children_of_one_parent_are_merged_at_the_first_position():
    parent_of = {"c1": "p2", "c2": "p1", "c3": "p2"}
    assert to_parents(["c1", "c2", "c3"], parent_of) == ["p2", "p1"]


def test_base_is_kept_and_only_new_chunks_are_appended():
    assert append_new(["가", "나", "다"], ["라", "나", "마", "바"], n_base=2, n_extra=2) == ["가", "나", "라", "마"]


def test_short_base_is_not_filled_with_more_extra_chunks():
    assert append_new(["가"], ["나", "다", "라"], n_base=2, n_extra=2) == ["가", "나", "다"]


def test_nothing_is_appended_when_n_extra_is_zero():
    assert append_new(["가", "나", "다"], ["라"], n_base=2, n_extra=0) == ["가", "나"]


# --- 하이브리드 검색기 ---


def parent(chunk_id, doc_id):
    return RetrievedChunk(chunk_id=chunk_id, doc_id=doc_id, text=f"{chunk_id}의 글", page_start=1, page_end=2, score=0)


PARENTS = {name: parent(name, doc_id) for name, doc_id in (("A", "R001"), ("B", "R001"), ("C", "R002"), ("D", "R002"), ("E", "R003"))}
# "보증금율"이 많이 나오는 child일수록 BM25에서 앞선다: B1, B2, C1, D1, E1 순서
CHILDREN = {"A1": "사업기간은 8개월", "B1": "보증금율 " * 5, "B2": "보증금율 " * 4, "C1": "보증금율 " * 3, "D1": "보증금율 " * 2, "E1": "보증금율"}


class FakeVector:
    """벡터 검색 대신 정해진 parent를 돌려준다. 받은 값은 calls에 남긴다."""

    def __init__(self, found):
        self.found, self.calls = found, []

    async def retrieve(self, query, doc_ids=None, top_k=4):
        self.calls.append((query, doc_ids, top_k))
        hits = [PARENTS[name].model_copy(update={"score": score}) for name, score in self.found]
        return [hit for hit in hits if doc_ids is None or hit.doc_id in doc_ids][:top_k]


def hybrid(found=(("A", 0.9), ("B", 0.8), ("E", 0.7)), candidate_k=20, n_bm25=2, aliases=None):
    vector = FakeVector(found)
    parent_of = {child: PARENTS[child[0]] for child in CHILDREN}
    return HybridRetriever(vector, BM25(CHILDREN), parent_of, candidate_k, n_bm25, aliases), vector


def names(retriever, *args, **options):
    return [hit.chunk_id for hit in asyncio.run(retriever.retrieve("보증금율", *args, **options))]


def test_top_k_is_the_total_and_bm25_adds_only_new_parents_at_the_end():
    retriever, vector = hybrid()
    # 4개 중 2개는 벡터 검색(A, B), 2개는 BM25. BM25가 먼저 찾은 B는 이미 있으므로 건너뛴다
    assert names(retriever, top_k=4) == ["A", "B", "C", "D"]
    assert vector.calls == [("보증금율", None, 2)]


def test_vector_scores_are_kept_and_bm25_chunks_have_zero():
    retriever, _ = hybrid()
    hits = asyncio.run(retriever.retrieve("보증금율", top_k=4))
    assert [hit.score for hit in hits] == [0.9, 0.8, 0, 0]
    assert hits[2].text == "C의 글"


def test_bm25_looks_at_candidate_k_children():
    retriever, _ = hybrid(candidate_k=3)   # B1, B2, C1까지만 본다
    assert names(retriever, top_k=4) == ["A", "B", "C"]


def test_both_searches_stay_in_the_given_notices():
    retriever, vector = hybrid(candidate_k=1)
    # 전체에서 1등인 B1(R001)이 아니라, 고른 공고 안의 1등을 붙인다
    assert names(retriever, ["R002"], top_k=4) == ["C"]
    assert vector.calls == [("보증금율", ["R002"], 2)]
    assert names(retriever, [], top_k=4) == []


def test_duplicate_notice_id_finds_the_representative_chunks():
    retriever, _ = hybrid(aliases={"R002": "R002", "R075": "R002"})
    assert names(retriever, ["R075"], top_k=4) == ["C", "D"]


def test_top_k_must_leave_room_for_the_vector_search():
    retriever, _ = hybrid(n_bm25=4)
    with pytest.raises(ValueError, match="top_k"):
        names(retriever, top_k=4)


# --- 설정과 청크 파일로 하이브리드 검색기 만들기 ---


def row(chunk_id, body, **extra):
    doc_id = chunk_id.partition("#")[0]
    return dict(chunk_id=chunk_id, doc_id=doc_id, org=f"{doc_id} 기관", biz="지어낸 사업", method="structure_v2",
                text=f"[{doc_id} 기관 | 지어낸 사업]\n{body}", pages=[3], page_start=3, page_end=3, **extra)


PARENT_ROWS = [row("R006#0", "예산은 3억 원이다.\n보증금율은 5%이다.", duplicate_doc_ids=["R075"]),
               row("R947#0", "사업기간은 8개월이다.", duplicate_doc_ids=["R948"])]
CHILD_ROWS = [row("R006#0:c1", "예산은 3억 원이다.", duplicate_doc_ids=["R075"], parent_chunk_id="R006#0"),
              row("R006#0:c2", "보증금율은 5%이다.", duplicate_doc_ids=["R075"], parent_chunk_id="R006#0"),
              row("R947#0:c1", "사업기간은 8개월이다.", duplicate_doc_ids=["R948"], parent_chunk_id="R947#0")]


@pytest.fixture
def settings(tmp_path):
    env = tmp_path / "test.env"
    env.write_text("")
    settings = replace(load_settings(env), data_dir=tmp_path, parent_child=ParentChildConfig(parent_path="parents.jsonl", candidate_k=20))
    settings.parent_chunk_file.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in PARENT_ROWS), encoding="utf-8")
    return settings


class FakeStore:
    """Chroma 색인 대신 언제나 R947의 child만 찾는다. 그래서 R006이 나오면 BM25가 찾은 것이다."""

    async def asimilarity_search_with_score(self, query, k, filter):
        documents = [d for d in structure_documents(CHILD_ROWS, None) if d.metadata["doc_id"] == "R947"]
        return [(d, 0.4) for d in documents if filter is None or d.metadata["doc_id"] in filter["doc_id"]["$in"]]


def test_builder_makes_a_hybrid_retriever_from_the_chunk_files(settings):
    retriever = hybrid_builder(settings, CHILD_ROWS, n_bm25=1)(FakeStore())

    # "R006"은 본문에 없고 머리말의 기관명에만 있다
    hits = asyncio.run(retriever.retrieve("R006 기관", top_k=2))
    assert [(hit.chunk_id, hit.score) for hit in hits] == [("R947#0", 0.6), ("R006#0", 0)]
    assert hits[1].text == "예산은 3억 원이다.\n보증금율은 5%이다."

    # 중복 공고 번호로 좁혀도 두 검색이 모두 대표 공고를 찾는다. R075는 BM25가, R948은 벡터 검색이 찾는다
    for duplicate, expected in (("R075", ("R006#0", 0)), ("R948", ("R947#0", 0.6))):
        hit, = asyncio.run(retriever.retrieve("R006 기관", [duplicate], top_k=2))
        assert (hit.chunk_id, hit.score) == expected


def test_builder_needs_the_parent_child_setting(settings):
    with pytest.raises(ConfigurationError, match="parent_child"):
        hybrid_builder(replace(settings, parent_child=None), CHILD_ROWS, n_bm25=1)
