"""질문셋별 검색 범위(evaluation/corpus.py)를 검사한다."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from evaluation.corpus import AGENT_V0_DOC_IDS, V0_DOC_IDS, ScopedRetriever
from evaluation.generation.files import QUESTION_SET_FILES
from src.config import PROJECT_ROOT


@pytest.mark.parametrize(("question_set", "doc_ids", "expected"), [
    ("V0", None, list(V0_DOC_IDS)),
    ("V0", ["R013", "R002"], ["R013"]),
    ("V0", ["R002"], []),   # 빈 목록은 "일치 없음"이다. None(전체)이 되면 안 된다
    ("V1", None, None),
    ("V1", ["R002"], ["R002"]),
    ("AG-V0", None, list(AGENT_V0_DOC_IDS)),
    ("AG-V0", ["R025", "R001"], ["R025"]),
])
def test_search_stays_in_the_question_set_documents(question_set, doc_ids, expected):
    inner = Mock(retrieve=AsyncMock(return_value=[]))
    asyncio.run(ScopedRetriever(inner, question_set).retrieve("질문", doc_ids=doc_ids, top_k=3))
    inner.retrieve.assert_awaited_once_with("질문", doc_ids=expected, top_k=3)


def test_trace_search_stays_in_the_question_set_documents_too():
    """CE 검색기는 retrieve_with_trace로 CE가 점수를 매긴 parent 전체도 준다. 범위를 좁히는 것은 retrieve와 같다."""
    inner = Mock(retrieve_with_trace=AsyncMock(return_value=(["hit"], "trace")))
    result = asyncio.run(ScopedRetriever(inner, "AG-V0").retrieve_with_trace("질문", doc_ids=["R025", "R001"], top_k=3))
    inner.retrieve_with_trace.assert_awaited_once_with("질문", doc_ids=["R025"], top_k=3)
    assert result == (["hit"], "trace")


def test_trace_is_none_for_a_retriever_without_one():
    inner = Mock(spec=["retrieve"], retrieve=AsyncMock(return_value=["hit"]))
    result = asyncio.run(ScopedRetriever(inner, "V0").retrieve_with_trace("질문", doc_ids=["R013", "R002"], top_k=3))
    inner.retrieve.assert_awaited_once_with("질문", doc_ids=["R013"], top_k=3)
    assert result == (["hit"], None)


def test_v0_questions_only_need_v0_documents():
    questions = json.loads(PROJECT_ROOT.joinpath("data", *QUESTION_SET_FILES["V0"]).read_text(encoding="utf-8"))
    used = {e["doc_id"] for q in questions for e in q["evidence"]}
    used |= {d for q in questions if q["absence_check"] for d in q["absence_check"]["doc_ids"]}
    assert used == set(V0_DOC_IDS)


def test_agent_v0_questions_only_need_the_eight_notices():
    path = PROJECT_ROOT / "data/evaluation/agent/v0/agent_v0_questions_50.json"
    questions = json.loads(path.read_text(encoding="utf-8"))
    assert {q["version"] for q in questions} == {"AG-V0"}
    used = {e["doc_id"] for q in questions for e in q["evidence"] if "doc_id" in e}
    assert used <= set(AGENT_V0_DOC_IDS)
