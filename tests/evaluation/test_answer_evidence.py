"""저장된 답변의 근거로 계산하는 유형별 Recall을 가상 청크로 검증한다."""

import pytest

from evaluation.retrieval.answer_evidence import answer_recall
from evaluation.retrieval.chunk_lookup import ChunkLookup
from evaluation.retrieval.dataset import Case, Citation, Group, Label, SearchInput


def case(qid, category, *quotes, exclusion=None):
    groups = [Group(group_id=f"G{i}", description="근거", evidence_indices=[i], match_type="all")
              for i in range(len(quotes))]
    label = Label(evaluation_mode="standard", relevant_doc_ids=["R001"], evidence_groups=groups,
                  filters={}, filter_source=None, standalone_question=None, retrieval_tags=[])
    return Case(qid, category, SearchInput("질문", [], {}),
                [Citation(doc_id="R001", quote=q, page=1) for q in quotes], label, exclusion)


def test_recall_by_category():
    bodies = ["예산 100원", "기간 3개월"]
    lookup = ChunkLookup(
        dict(chunk_id=f"R001#{i}", doc_id="R001", text="[사업]\n" + body, pages=[1], spans=[["", 1, 0, len(body)]])
        for i, body in enumerate(bodies))
    cases = {c.qid: c for c in (
        case("C-01", "follow_up", *bodies), case("C-02", "follow_up", bodies[0]),
        case("F-01", "simple_fact", bodies[1]), case("N-01", "not_in_document", exclusion="no_answer"))}

    def answer(qid, *chunks):
        # 생성 결과의 contexts는 머리말을 붙인 글이다. 청크 번호로 원문을 찾으므로 글은 쓰지 않는다
        return {"qid": qid, "contexts": [{"chunk_id": f"R001#{i}", "doc_id": "R001", "text": "다른 글"} for i in chunks]}

    result = answer_recall([answer("C-01", 0), answer("C-02", 1, 0), answer("F-01"), answer("N-01", 0)], cases, lookup)
    assert result == {"follow_up": (pytest.approx(0.75), 2), "simple_fact": (0.0, 1)}
