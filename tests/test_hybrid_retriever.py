"""BM25와 하이브리드 검색기(src/retrieval/bm25.py, combine.py, hybrid.py) 테스트. 글은 모두 지어낸 것이다."""

import asyncio
import json
import unicodedata
from dataclasses import replace

import pytest

from src.config import ConfigurationError, HybridConfig, ParentChildConfig, RerankingConfig, load_settings
from src.retrieval.bm25 import BM25, split_letters
from src.retrieval.combine import append_new, mix_ranks, to_parents
from src.retrieval.contract import RetrievedChunk
from src.retrieval.factory import retriever_builder
from src.retrieval.hybrid import HybridRetriever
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


@pytest.mark.parametrize("top_k", [0, -1])
def test_top_k_below_one_is_rejected(top_k):
    """팀의 다른 검색기와 같은 규칙이다. -1로 자르면 오류 없이 "마지막 하나를 뺀 전부"가 된다."""
    with pytest.raises(ValueError, match="top_k"):
        BM25({"가": "예산", "나": "예산"}).search("예산", top_k=top_k)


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


def test_chunk_listed_twice_in_extra_is_appended_once():
    assert append_new(["가"], ["나", "나", "다"], n_base=1, n_extra=2) == ["가", "나", "다"]


def test_short_base_is_not_filled_with_more_extra_chunks():
    assert append_new(["가"], ["나", "다", "라"], n_base=2, n_extra=2) == ["가", "나", "다"]


def test_nothing_is_appended_when_n_extra_is_zero():
    assert append_new(["가", "나", "다"], ["라"], n_base=2, n_extra=0) == ["가", "나"]


@pytest.mark.parametrize("counts", [{"n_base": -1, "n_extra": 2}, {"n_base": 2, "n_extra": -1}])
def test_negative_counts_are_rejected(counts):
    """목록을 [:-1]로 자르면 오류 없이 "마지막 하나를 뺀 전부"가 된다."""
    with pytest.raises(ValueError, match="0 이상"):
        append_new(["가", "나", "다"], ["라", "마"], **counts)


# --- 두 순위를 섞기 ---


def test_chunk_found_by_both_searches_comes_first():
    # "다"는 두 검색에서 모두 2위다. 한쪽에서만 1위인 "가", "나"보다 앞에 온다
    assert mix_ranks([["가", "다"], ["나", "다"]]) == ["다", "가", "나"]


def test_equal_ranks_follow_the_order_of_the_searches():
    assert mix_ranks([["나", "라"], ["가", "다"]]) == ["나", "가", "라", "다"]


def test_small_constant_makes_the_first_place_count_more():
    # "가"는 한쪽에서만 1위, "나"는 두 검색에서 모두 4위다
    rankings = [["가", "x1", "x2", "나"], ["y1", "y2", "y3", "나"]]
    assert mix_ranks(rankings)[0] == "나"
    assert mix_ranks(rankings, constant=1)[0] == "가"


def test_ranks_start_at_one():
    # 순위를 1부터 세면 "가"는 1/2, "나"는 1/3 + 1/3이다. 0부터 세면 둘 다 1이 되어 "가"가 앞에 온다
    assert mix_ranks([["가", "나"], ["다", "나"]], constant=1)[0] == "나"


# --- 하이브리드 검색기 ---


def parent(chunk_id, doc_id):
    return RetrievedChunk(chunk_id=chunk_id, doc_id=doc_id, text=f"{chunk_id}의 글", page_start=1, page_end=2, score=0)


PARENTS = {name: parent(name, doc_id) for name, doc_id in (("A", "R001"), ("B", "R001"), ("C", "R002"), ("D", "R002"), ("E", "R003"))}
# "보증금율"이 많이 나오는 child일수록 BM25에서 앞선다: B1, B2, C1, D1, E1 순서
CHILDREN = {"A1": "사업기간은 8개월", "B1": "보증금율 " * 5, "B2": "보증금율 " * 4, "C1": "보증금율 " * 3, "D1": "보증금율 " * 2, "E1": "보증금율"}


class FakeVector:
    """벡터 검색 대신 정해진 child를 돌려준다. 받은 값은 calls에 남긴다."""

    def __init__(self, found):
        self.found, self.calls = found, []

    async def retrieve(self, query, doc_ids=None, top_k=4):
        self.calls.append((query, doc_ids, top_k))
        hits = [parent(child, PARENTS[child[0]].doc_id).model_copy(update={"score": score}) for child, score in self.found]
        return [hit for hit in hits if doc_ids is None or hit.doc_id in doc_ids][:top_k]


def hybrid(found=(("A1", 0.9), ("B1", 0.8), ("B2", 0.75), ("E1", 0.7)), candidate_k=20, **options):
    vector = FakeVector(found)
    parent_of = {child: PARENTS[child[0]] for child in CHILDREN}
    return HybridRetriever(vector, BM25(CHILDREN), parent_of, candidate_k, **{"n_bm25": 2, **options}), vector


def names(retriever, *args, **options):
    return [hit.chunk_id for hit in asyncio.run(retriever.retrieve("보증금율", *args, **options))]


def test_top_k_is_the_total_and_bm25_adds_only_new_parents_at_the_end():
    retriever, vector = hybrid()
    # 4개 중 2개는 벡터 검색(A, B), 2개는 BM25. BM25가 먼저 찾은 B는 이미 있으므로 건너뛴다
    assert names(retriever, top_k=4) == ["A", "B", "C", "D"]
    assert vector.calls == [("보증금율", None, 20)]


def test_every_parent_of_both_searches_is_returned_when_the_shares_are_as_large_as_candidate_k():
    """CE에 두 검색의 parent 전체를 넘길 때 쓰는 값이다(n_bm25 = candidate_k, top_k = candidate_k × 2)."""
    retriever, _ = hybrid(candidate_k=20, n_bm25=20)
    # 벡터 검색의 parent A, B, E 뒤에 BM25만 찾은 C, D가 붙는다. 모자라는 자리는 채우지 않는다
    assert names(retriever, top_k=40) == ["A", "B", "E", "C", "D"]


def test_bm25_can_come_first():
    retriever, _ = hybrid(method="bm25_first")
    # BM25의 B, C가 앞에 온다. 벡터 검색의 B는 이미 있으므로 건너뛰고 그다음 E까지 본다
    assert names(retriever, top_k=4) == ["B", "C", "A", "E"]
    # 두 검색의 몫이 다를 때: BM25 1개(B) + 벡터 검색 2개(A, E)
    retriever, _ = hybrid(n_bm25=1, method="bm25_first")
    assert names(retriever, top_k=3) == ["B", "A", "E"]


def test_ranks_are_mixed_by_child_before_changing_to_parents():
    # 벡터 E1, A1, D1 / BM25 B1, B2, C1. D1과 C1은 똑같이 3위라 앞에 적은 벡터 검색의 D가 먼저다.
    # parent로 먼저 바꾸면 B1과 B2가 하나로 합쳐져 C가 2위가 되고, D 대신 C가 들어온다
    retriever, _ = hybrid(found=(("E1", 0.9), ("A1", 0.8), ("D1", 0.7)), candidate_k=3, method="rrf")
    assert names(retriever, top_k=4) == ["E", "B", "A", "D"]


def test_vector_scores_are_kept_and_bm25_chunks_have_zero():
    retriever, _ = hybrid()
    hits = asyncio.run(retriever.retrieve("보증금율", top_k=4))
    # B의 점수는 B의 child 중 가장 앞선 B1의 점수다
    assert [hit.score for hit in hits] == [0.9, 0.8, 0, 0]
    assert hits[2].text == "C의 글"


def test_chunk_appended_by_bm25_has_zero_even_if_vector_search_found_it_later():
    retriever, _ = hybrid(n_bm25=3)
    hits = asyncio.run(retriever.retrieve("보증금율", top_k=5))
    # E는 벡터 검색의 3위(0.7)이지만 벡터 검색의 몫 2개에 들지 못했고, BM25가 붙였다. 0.7을 주면 앞의 C, D(0)보다 커진다
    assert [(hit.chunk_id, hit.score) for hit in hits] == [("A", 0.9), ("B", 0.8), ("C", 0), ("D", 0), ("E", 0)]


@pytest.mark.parametrize("method", ["bm25_first", "rrf"])
def test_scores_follow_the_order_when_vector_search_is_not_first(method):
    """Retriever의 약속은 "score가 큰 순서"다. 벡터 검색의 점수를 그대로 두면 순서와 맞지 않는다."""
    retriever, _ = hybrid(method=method)
    hits = asyncio.run(retriever.retrieve("보증금율", top_k=4))
    assert [hit.score for hit in hits] == [1, 1 / 2, 1 / 3, 1 / 4]


def test_bm25_looks_at_candidate_k_children():
    retriever, _ = hybrid(candidate_k=3)   # B1, B2, C1까지만 본다
    assert names(retriever, top_k=4) == ["A", "B", "C"]


def test_both_searches_stay_in_the_given_notices():
    retriever, vector = hybrid(candidate_k=1)
    # 전체에서 1등인 B1(R001)이 아니라, 고른 공고 안의 1등을 붙인다
    assert names(retriever, ["R002"], top_k=4) == ["C"]
    assert vector.calls == [("보증금율", ["R002"], 1)]
    assert names(retriever, [], top_k=4) == []


def test_duplicate_notice_id_finds_the_representative_chunks():
    retriever, _ = hybrid(aliases={"R002": "R002", "R075": "R002"})
    assert names(retriever, ["R075"], top_k=4) == ["C", "D"]


@pytest.mark.parametrize("method", ["vector_first", "bm25_first"])
def test_top_k_must_leave_room_for_the_vector_search(method):
    retriever, vector = hybrid(n_bm25=4, method=method)
    with pytest.raises(ValueError, match="top_k"):
        names(retriever, top_k=4)
    assert vector.calls == []   # 질문을 임베딩하기 전에 멈춘다


def test_mixing_uses_only_the_total():
    retriever, _ = hybrid(n_bm25=4, method="rrf")
    assert len(names(retriever, top_k=2)) == 2
    with pytest.raises(ValueError, match="top_k"):
        names(retriever, top_k=0)


@pytest.mark.parametrize(("options", "message"), [({"n_bm25": -1}, "n_bm25"), ({"method": "bm25"}, "vector_first")])
def test_wrong_options_are_rejected_before_any_question(options, message):
    with pytest.raises(ValueError, match=message):
        hybrid(**options)


def test_child_missing_from_the_chunk_file_is_reported():
    retriever, _ = hybrid(found=(("A9", 0.9),))
    with pytest.raises(ValueError, match="A9"):
        names(retriever, top_k=4)


# --- 설정 파일의 [hybrid]로 하이브리드 검색기 만들기 (src/retrieval/factory.py의 retriever_builder) ---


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


def build(settings, top_k=2, **hybrid):
    """설정 파일에 [hybrid]를 적었을 때 서버와 평가가 만드는 검색기."""
    settings = replace(settings, hybrid=HybridConfig(**hybrid), retrieval=replace_top_k(settings, top_k))
    return retriever_builder(settings, CHILD_ROWS)(FakeStore())


def replace_top_k(settings, top_k):
    return settings.retrieval.model_copy(update={"top_k": top_k})


def test_builder_makes_a_hybrid_retriever_from_the_chunk_files(settings):
    retriever = build(settings, method="vector_first", n_bm25=1)
    assert isinstance(retriever, HybridRetriever)

    # "R006"은 본문에 없고 머리말의 기관명에만 있다
    hits = asyncio.run(retriever.retrieve("R006 기관", top_k=2))
    assert [(hit.chunk_id, hit.score) for hit in hits] == [("R947#0", 0.6), ("R006#0", 0)]
    assert hits[1].text == "예산은 3억 원이다.\n보증금율은 5%이다."

    # 중복 공고 번호로 좁혀도 두 검색이 모두 대표 공고를 찾는다. R075는 BM25가, R948은 벡터 검색이 찾는다
    for duplicate, expected in (("R075", ("R006#0", 0)), ("R948", ("R947#0", 0.6))):
        hit, = asyncio.run(retriever.retrieve("R006 기관", [duplicate], top_k=2))
        assert (hit.chunk_id, hit.score) == expected


def test_builder_passes_the_method(settings):
    retriever = build(settings, method="bm25_first", n_bm25=1)
    assert [hit.chunk_id for hit in asyncio.run(retriever.retrieve("R006 기관", top_k=2))] == ["R006#0", "R947#0"]


def test_builder_makes_the_mixing_retriever_without_a_share(settings):
    """rrf는 n_bm25를 적지 않는다. 두 검색의 1위가 섞여 나오고, 합이 같으면 먼저 적은 벡터 검색이 앞이다."""
    retriever = build(settings, method="rrf")
    assert [hit.chunk_id for hit in asyncio.run(retriever.retrieve("R006 기관", top_k=2))] == ["R947#0", "R006#0"]


def test_builder_needs_the_parent_child_setting(settings):
    with pytest.raises(ConfigurationError, match="parent_child"):
        retriever_builder(replace(settings, parent_child=None, hybrid=HybridConfig(method="rrf")), CHILD_ROWS)


class FakeScorer:
    """CE 모델 대신 "보증금율"이 든 본문에 높은 점수를 준다. 받은 본문은 calls에 남긴다."""

    identity = {"model": "fake"}

    def __init__(self, *args):
        self.calls = []

    async def score(self, query, texts):
        from src.retrieval.parent_reranker import PairScore

        self.calls.append(list(texts))
        return [PairScore(5.0 if "보증금율" in text else -5.0, 10, 10) for text in texts]


def test_builder_reranks_the_hybrid_parents_when_both_sections_are_written(settings, monkeypatch):
    """[hybrid]와 [reranking]이 함께 있으면 HybridRetriever가 고른 n_parents개를 CE가 줄 세워 top_k개만 돌려준다."""
    from src.retrieval.parent_reranker import ParentPoolRerankingRetriever

    scorers = []
    monkeypatch.setattr("src.retrieval.bge_reranker.BgeCrossEncoder", lambda *args: scorers.append(FakeScorer()) or scorers[-1])
    both = replace(settings, hybrid=HybridConfig(method="vector_first", n_bm25=1, n_parents=2), reranking=RerankingConfig(),
                   retrieval=replace_top_k(settings, 1))
    retriever = retriever_builder(both, CHILD_ROWS)(FakeStore())
    assert isinstance(retriever, ParentPoolRerankingRetriever)

    # 벡터 검색은 R947만 찾고 BM25가 R006을 붙인다. top_k가 1이어도 CE는 두 parent를 모두 본다
    hits = asyncio.run(retriever.retrieve("R006 기관", top_k=1))
    assert scorers[0].calls == [["사업기간은 8개월이다.", "예산은 3억 원이다.\n보증금율은 5%이다."]]
    assert [(hit.chunk_id, hit.score) for hit in hits] == [("R006#0", 5.0)]
    # 공고를 좁히면 CE도 그 공고의 parent만 본다
    assert [hit.chunk_id for hit in asyncio.run(retriever.retrieve("R006 기관", ["R948"], top_k=1))] == ["R947#0"]
    assert scorers[0].calls[-1] == ["사업기간은 8개월이다."]


@pytest.mark.parametrize(("n_parents", "reranking"), [(None, RerankingConfig()), (2, None)])
def test_builder_needs_the_number_of_parents_exactly_when_reranking(settings, monkeypatch, n_parents, reranking):
    """모델을 올리기 전에 멈춘다."""
    monkeypatch.setattr("src.retrieval.bge_reranker.BgeCrossEncoder", lambda *args: pytest.fail("모델을 올리면 안 됨"))
    wrong = replace(settings, hybrid=HybridConfig(method="rrf", n_parents=n_parents), reranking=reranking)
    with pytest.raises(ConfigurationError, match="n_parents"):
        retriever_builder(wrong, CHILD_ROWS)


def test_run_info_records_the_hybrid_setting(settings):
    from evaluation import runs

    assert runs.hybrid_record(settings) is None
    record = runs.hybrid_record(replace(settings, hybrid=HybridConfig(method="vector_first", n_bm25=4)))
    assert record["method"] == "vector_first" and record["n_bm25"] == 4 and record["candidate_k"] == 20
    assert record["bm25"]["k1"] == 1.5 and record["bm25"]["b"] == 0.75 and record["rrf_constant"] == 60
    assert record["n_parents"] is None
    assert runs.hybrid_record(replace(settings, hybrid=HybridConfig(method="rrf", n_parents=8)))["n_parents"] == 8
