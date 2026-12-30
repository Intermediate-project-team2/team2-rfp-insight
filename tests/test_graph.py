"""실제 그래프(src/agents/graph.py). 가짜 LLM과 메모리 checkpointer로 실행하므로 DB와 OpenAI가 필요 없다.

가짜 LLM의 응답 목록에서 answer(...)는 agent가 내는 답변이다. 출처가 틀려 answer node가 다시 쓰게 할 때만 answer(...)가 하나 더 온다.
"""

import asyncio
from datetime import date

import pytest
from fake_llm import ScriptedChatModel, answer, call
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from src.agents.graph import build_graph
from src.agents.nodes import AnswerDraft, AnswerFormatError, DraftCitation, build_citations
from src.agents.tools.calculate import calculate, days_between

TODAY = date(2026, 12, 19)
BUDGET = {
    "source_id": "R923:budget",
    "doc_id": "R923",
    "title": "스마트 가로등 통합관제",
    "page": 12,
    "text": "사업예산: 350,000,000원 (VAT 포함)",
    "quote_is_text": True,
}
NOTICE = {"source_id": "R923", "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": None, "text": None, "quote_is_text": False}
CHUNK = {
    "source_id": "R923#0006",
    "doc_id": "R923",
    "title": "스마트 가로등 통합관제",
    "page": 31,
    "text": "보안 요구사항\n개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
    "quote_is_text": False,
}
STAFF = {
    "source_id": "C002:staff:5b1e0c2a",
    "doc_id": None,
    "title": "나루컨설팅",
    "page": None,
    "text": "이름: 윤태호, 역할: PM, 기술등급: 특급, 입사일: 2019-03-01",
    "quote_is_text": True,
    "client_id": "C002",
    "field": "staff",
}


def make_tools(tool_calls: list, failures: list | None = None):
    """DB 없이 정해진 결과를 주는 도구. 불린 내용은 tool_calls에 남는다."""

    @tool(response_format="content_and_artifact")
    def select_metadata_with_doc_ids(doc_ids: list[str]):
        """metadata 조회"""
        tool_calls.append(("select_metadata_with_doc_ids", doc_ids))
        return '{"documents": [{"doc_id": "R923", "budget": {"value_krw": 350000000, "source_id": "R923:budget"}}]}', [NOTICE, BUDGET]

    @tool(response_format="content_and_artifact")
    def retrieve_with_query_and_doc_ids(query: str, doc_ids: list[str] | None = None):
        """본문 검색"""
        tool_calls.append(("retrieve_with_query_and_doc_ids", query))
        if failures:
            raise failures.pop()
        return '{"chunks": [{"source_id": "R923#0006", "text": "보안 요구사항 ..."}]}', [CHUNK]

    @tool(response_format="content_and_artifact")
    def select_profile_with_client_ids(client_ids: list[str]):
        """고객사 프로필 조회"""
        tool_calls.append(("select_profile_with_client_ids", client_ids))
        return '{"clients": [{"client_id": "C002", "staff": [{"name": "윤태호", "source_id": "C002:staff:5b1e0c2a"}]}]}', [STAFF]

    return [
        select_metadata_with_doc_ids,
        retrieve_with_query_and_doc_ids,
        select_profile_with_client_ids,
        calculate,
        days_between,
    ]


def question(content: str, message_id: str) -> dict:
    return {"messages": [HumanMessage(content, id=message_id)], "result": None}


def run(graph, graph_input, thread_id: str = "c_1"):
    """그래프를 끝까지 실행하고 (보낸 step 목록, 마지막 state)를 돌려준다."""

    async def work():
        config = {"configurable": {"thread_id": thread_id}}
        steps = [chunk["step"] async for chunk in graph.astream(graph_input, config, stream_mode="custom")]
        return steps, await graph.aget_state(config)

    return asyncio.run(work())


def build(responses: list, tool_calls: list | None = None, failures: list | None = None, checkpointer=None):
    llm = ScriptedChatModel(responses=responses)
    tools = make_tools([] if tool_calls is None else tool_calls, failures)
    return build_graph(checkpointer or InMemorySaver(), llm, tools, today=lambda: TODAY), llm


def test_greeting_is_answered_without_tools_or_citations():
    graph, llm = build([answer("안녕하세요. 궁금한 공고를 말씀해 주세요.")])

    steps, state = run(graph, question("안녕", "m_1"))

    assert steps == ["analyze", "answer"]
    assert state.next == ()
    assert state.values["result"] == {
        "type": "answer",
        "content": "안녕하세요. 궁금한 공고를 말씀해 주세요.",
        "citations": [],
    }
    assert llm.responses == []


def test_metadata_answer_takes_document_page_and_quote_from_the_source():
    tool_calls = []
    graph, _ = build(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            # LLM이 quote를 다르게 적어도 metadata의 원문을 쓴다.
            answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", "예산 3.5억")),
        ],
        tool_calls,
    )

    steps, state = run(graph, question("스마트 가로등 통합관제 예산 얼마야?", "m_1"))

    assert steps == ["analyze", "find", "analyze", "answer"]
    assert tool_calls == [("select_metadata_with_doc_ids", ["R923"])]
    assert state.values["result"]["citations"] == [
        {
            "number": 1,
            "doc_id": "R923",
            "title": "스마트 가로등 통합관제",
            "page": 12,
            "quote": "사업예산: 350,000,000원 (VAT 포함)",
            "client_id": None,
            "field": None,
        }
    ]


def test_chunk_answer_keeps_the_quote_the_model_copied_from_the_chunk():
    graph, _ = build(
        [
            call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]),
            # 줄바꿈과 띄어쓰기가 조금 달라도 같은 문장으로 본다.
            answer("개인정보는 암호화해 저장해야 합니다. [1]", ("R923#0006", " 개인정보는 안전한 알고리즘으로  암호화하여 저장하여야 한다.")),
        ]
    )

    steps, state = run(graph, question("보안 요구사항 정리해줘", "m_1"))

    assert steps == ["analyze", "search", "analyze", "answer"]
    assert state.values["result"]["citations"] == [
        {
            "number": 1,
            "doc_id": "R923",
            "title": "스마트 가로등 통합관제",
            "page": 31,
            "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
            "client_id": None,
            "field": None,
        }
    ]


def test_quote_that_is_not_in_the_chunk_is_dropped():
    graph, _ = build(
        [
            call("retrieve_with_query_and_doc_ids", query="보안 요구사항"),
            answer("2단계 인증을 적용해야 합니다. [1]", ("R923#0006", "관리자 계정은 2단계 인증을 적용하여야 한다.")),
        ]
    )

    _, state = run(graph, question("보안 요구사항 정리해줘", "m_1"))

    [citation] = state.values["result"]["citations"]
    assert (citation["page"], citation["quote"]) == (31, None)


def test_source_of_the_notice_itself_has_no_page_or_quote():
    graph, _ = build(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            answer("조건에 맞는 공고는 1건입니다.\n\n1. 스마트 가로등 통합관제 [1]", ("R923", None)),
        ]
    )

    _, state = run(graph, question("가로등 공고 보여줘", "m_1"))

    assert state.values["result"]["citations"] == [
        {"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": None, "quote": None,
         "client_id": None, "field": None}
    ]


def test_client_profile_answer_cites_the_client_and_the_kind_of_row():
    tool_calls = []
    graph, _ = build(
        [
            call("select_profile_with_client_ids", client_ids=["C002"]),
            call("retrieve_with_query_and_doc_ids", query="PM 자격 요건", doc_ids=["R923"]),
            # 고객사 출처는 공고 문서가 아니라서 doc_id와 page가 없고, quote는 LLM이 적지 않아도 그 행의 글이다.
            answer(
                "윤태호 PM은 특급기술자입니다. [1] 공고는 개인정보 암호화를 요구합니다. [2]",
                ("C002:staff:5b1e0c2a", None),
                ("R923#0006", "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."),
            ),
        ],
        tool_calls,
    )

    steps, state = run(graph, question("나루컨설팅의 윤태호 PM이 이 공고에 참여할 수 있어?", "m_1"))

    assert steps == ["analyze", "client", "analyze", "search", "analyze", "answer"]
    assert tool_calls == [("select_profile_with_client_ids", ["C002"]), ("retrieve_with_query_and_doc_ids", "PM 자격 요건")]
    assert state.values["result"]["citations"] == [
        {
            "number": 1,
            "doc_id": None,
            "title": "나루컨설팅",
            "page": None,
            "quote": "이름: 윤태호, 역할: PM, 기술등급: 특급, 입사일: 2019-03-01",
            "client_id": "C002",
            "field": "staff",
        },
        {
            "number": 2,
            "doc_id": "R923",
            "title": "스마트 가로등 통합관제",
            "page": 31,
            "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
            "client_id": None,
            "field": None,
        },
    ]


def test_long_quote_is_cut_to_500_characters():
    long_text = "가" * 600
    chunk = {**CHUNK, "source_id": "R923#0009", "text": long_text}

    @tool(response_format="content_and_artifact")
    def retrieve_with_query_and_doc_ids(query: str):
        """본문 검색"""
        return "{}", [chunk]

    llm = ScriptedChatModel(
        responses=[call("retrieve_with_query_and_doc_ids", query="질문"), answer("답 [1]", ("R923#0009", long_text))]
    )
    graph = build_graph(InMemorySaver(), llm, [retrieve_with_query_and_doc_ids], today=lambda: TODAY)

    _, state = run(graph, question("질문", "m_1"))

    assert state.values["result"]["citations"][0]["quote"] == "가" * 500


def chunk_of_pieces(*pieces: tuple[str, int, str]) -> dict:
    """(구분자, page, 조각)을 이어 여러 page에 걸친 chunk 출처를 만든다. 첫 조각의 구분자는 text에 넣지 않는다."""
    text = pieces[0][2] + "".join(separator + piece for separator, _, piece in pieces[1:])
    # 시작과 끝은 원문 그 page의 위치라서 chunk 안의 위치와 다르다. 길이만 조각과 같다.
    spans = [(separator, page, 100, 100 + len(piece)) for separator, page, piece in pieces]
    return {**CHUNK, "source_id": "R923#0003", "page": pieces[0][1], "text": text, "spans": spans}


# 5 ~ 7쪽에 걸친 chunk. tools node가 넣은 page는 시작 page인 5다.
THREE_PAGES = chunk_of_pieces(
    ("\n\n", 5, "추진체계"),
    ("\n\n", 5, "발주기관은 사업을 총괄한다."),
    ("\n\n", 6, "사업 수행업체는 기능 고도화를\n수행한다."),
    ("\n\n", 6, "산출물은 검수 후"),
    ("\n", 7, "제출한다."),
    ("\n\n", 7, "발주기관은 사업을 총괄한다."),
)


def cite(source: dict, quote: str | None) -> tuple[int | None, str | None]:
    draft = AnswerDraft(content="답 [1]", citations=[DraftCitation(source_id=source["source_id"], quote=quote)])
    [citation] = build_citations(draft, {source["source_id"]: source})
    return citation["page"], citation["quote"]


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        ("추진체계", 5),
        ("제출한다.", 7),
        # chunk의 줄바꿈이 quote에서는 빈칸이다.
        ("사업 수행업체는 기능 고도화를 수행한다.", 6),
        # 두 page에 걸친 문장은 시작하는 page
        ("산출물은 검수 후 제출한다.", 6),
        # 같은 문구가 5쪽과 7쪽에 있으면 처음 나온 page
        ("발주기관은 사업을 총괄한다.", 5),
    ],
)
def test_chunk_citation_points_to_the_page_where_the_quote_starts(quote, page):
    assert cite(THREE_PAGES, quote) == (page, quote)


def test_spans_read_back_from_a_checkpoint_are_lists():
    source = {**THREE_PAGES, "spans": [list(span) for span in THREE_PAGES["spans"]]}
    assert cite(source, "제출한다.") == (7, "제출한다.")


@pytest.mark.parametrize(
    "spans",
    [
        None,  # 이 값이 생기기 전에 저장된 출처
        [],  # spans를 모르는 검색 구현
        THREE_PAGES["spans"][:-1],  # 길이의 합이 text와 다름
    ],
)
def test_chunk_citation_keeps_the_first_page_without_usable_spans(spans):
    source = {key: value for key, value in THREE_PAGES.items() if key != "spans"}
    if spans is not None:
        source["spans"] = spans
    assert cite(source, "제출한다.") == (5, "제출한다.")


def test_chunk_citation_keeps_the_first_page_without_a_quote():
    assert cite(THREE_PAGES, None) == (5, None)
    # chunk에 없는 문장은 quote로 내보내지 않으므로 page도 찾지 않는다.
    assert cite(THREE_PAGES, "감리법인은 산출물을 검토한다.") == (5, None)


def test_metadata_citation_keeps_its_page_even_with_spans():
    # metadata 값의 page는 documents 테이블의 값이다. spans가 있어도 바꾸지 않는다.
    source = {**BUDGET, "spans": [("\n\n", 99, 0, len(BUDGET["text"]))]}
    assert cite(source, None) == (12, BUDGET["text"])


def test_answer_cites_the_page_of_the_quote_found_by_the_search_tool():
    # 도구가 준 출처는 checkpoint에 저장됐다가 answer node가 읽는다.
    @tool(response_format="content_and_artifact")
    def retrieve_with_query_and_doc_ids(query: str):
        """본문 검색"""
        return "{}", [THREE_PAGES]

    llm = ScriptedChatModel(
        responses=[
            call("retrieve_with_query_and_doc_ids", query="추진체계"),
            answer("수행업체가 기능을 고도화합니다. [1]", ("R923#0003", "사업 수행업체는 기능 고도화를 수행한다.")),
        ]
    )
    graph = build_graph(InMemorySaver(), llm, [retrieve_with_query_and_doc_ids], today=lambda: TODAY)

    _, state = run(graph, question("추진체계에서 수행업체의 역할은?", "m_1"))

    [citation] = state.values["result"]["citations"]
    assert (citation["page"], citation["quote"]) == (6, "사업 수행업체는 기능 고도화를 수행한다.")


WRONG_DRAFTS = [
    # 도구 결과에 없는 출처
    (answer("예산은 3억 5천만 원입니다. [1]", ("R999:budget", None)), "R999:budget"),
    # 본문의 번호에 대응하는 출처가 없음
    (answer("예산은 3억 5천만 원입니다. [1] 기간은 8개월입니다. [2]", ("R923:budget", None)), "본문의 번호 [1, 2], 출처 1개"),
    # 본문에서 쓰지 않은 출처
    (answer("예산은 3억 5천만 원입니다.", ("R923:budget", None)), "본문의 번호 [], 출처 1개"),
]


@pytest.mark.parametrize(("draft", "reason"), WRONG_DRAFTS)
def test_answer_with_wrong_citations_is_written_again_once(draft, reason, caplog):
    graph, llm = build(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            draft,
            answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)),
        ]
    )

    with caplog.at_level("WARNING"):
        steps, state = run(graph, question("스마트 가로등 통합관제 예산 얼마야?", "m_1"))

    assert steps == ["analyze", "find", "analyze", "answer"]
    assert [citation["page"] for citation in state.values["result"]["citations"]] == [12]
    # 다시 쓸 때는 agent가 본 대화에 앞의 답변과 틀린 이유를 붙여 받는다.
    system, *conversation, rejected, feedback = llm.calls[-1]
    assert conversation == llm.calls[-2][1:]
    # 도구 없이 다시 쓰므로 지시문에는 답변 규칙만 있다.
    assert "# 출처(citations)" in system.content and "# 도구를 고르는 순서" not in system.content
    assert draft.tool_calls[0]["args"]["content"] in rejected.content
    assert reason in feedback.content
    # 틀린 이유를 log와 checkpoint에 남긴다. 답변 본문은 log에 남기지 않는다.
    assert "conversation_id=c_1" in caplog.text and reason in caplog.text
    assert "3억 5천만 원" not in caplog.text
    [saved] = state.values["rejected_drafts"]
    assert reason in saved["reason"]
    assert saved["content"] == draft.tool_calls[0]["args"]["content"]
    # 버린 답변과 틀린 이유는 대화에 남지 않는다.
    assert [message.content for message in state.values["messages"] if message.type != "tool"] == [
        "스마트 가로등 통합관제 예산 얼마야?",
        "",
        "예산은 3억 5천만 원입니다. [1]",
    ]


@pytest.mark.parametrize(("draft", "reason"), WRONG_DRAFTS)
def test_answer_with_wrong_citations_twice_fails_and_is_not_saved_as_the_result(draft, reason):
    checkpointer = InMemorySaver()
    graph, llm = build(
        [call("select_metadata_with_doc_ids", doc_ids=["R923"]), draft, draft], checkpointer=checkpointer
    )

    with pytest.raises(AnswerFormatError) as raised:
        run(graph, question("스마트 가로등 통합관제 예산 얼마야?", "m_1"))

    # 오류 문구는 checkpoint에 남으므로 틀린 이유와 버린 답변을 담는다.
    assert reason in str(raised.value)
    assert draft.tool_calls[0]["args"]["content"] in str(raised.value)
    assert llm.responses == []
    state = asyncio.run(graph.aget_state({"configurable": {"thread_id": "c_1"}}))
    assert state.values["result"] is None
    assert state.next == ("answer",)


def test_rejected_drafts_do_not_carry_over_to_the_next_question():
    graph, _ = build(
        [
            answer("해당 공고가 없습니다. [1]", ("R999", None)),
            answer("해당 공고가 없습니다."),
            answer("안녕하세요."),
        ]
    )

    _, first = run(graph, question("없는 공고 찾아줘", "m_1"))
    _, second = run(graph, question("안녕", "m_2"))

    assert len(first.values["rejected_drafts"]) == 1
    assert second.values["rejected_drafts"] == []


def test_calculation_sends_the_calculate_step():
    graph, llm = build(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            call("days_between", start_date="2026-12-19", end_date="2027-01-05"),
            answer("17일 남았습니다. [1]", ("R923:budget", None)),
        ]
    )

    steps, _ = run(graph, question("마감까지 며칠 남았어?", "m_1"))

    assert steps == ["analyze", "find", "analyze", "calculate", "analyze", "answer"]
    # 계산 결과를 다음 agent 호출이 받는다.
    assert llm.calls[2][-1].content == "17일"


def test_several_tools_called_at_once_all_run():
    tool_calls = []
    both = AIMessage(
        content="",
        tool_calls=[
            {"name": "select_metadata_with_doc_ids", "args": {"doc_ids": ["R923"]}, "id": "call_a"},
            {"name": "retrieve_with_query_and_doc_ids", "args": {"query": "보안"}, "id": "call_b"},
        ],
    )
    graph, llm = build([both, answer("답 [1] [2]", ("R923:budget", None), ("R923#0006", None))], tool_calls)

    steps, state = run(graph, question("예산과 보안 요구사항 알려줘", "m_1"))

    assert steps == ["analyze", "find", "search", "analyze", "answer"]
    assert [name for name, _ in tool_calls] == ["select_metadata_with_doc_ids", "retrieve_with_query_and_doc_ids"]
    assert [message.tool_call_id for message in llm.calls[1] if isinstance(message, ToolMessage)] == ["call_a", "call_b"]
    assert [citation["page"] for citation in state.values["result"]["citations"]] == [12, 31]


def test_answer_given_together_with_another_tool_is_not_accepted():
    # 함께 부른 도구의 결과를 보지 않고 쓴 답변이다. 도구만 실행하고 답변은 다시 내게 한다.
    tool_calls = []
    together = call("select_metadata_with_doc_ids", doc_ids=["R923"])
    early = answer("예산은 모릅니다.")
    together.tool_calls.extend(early.tool_calls)
    graph, llm = build([together, answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", None))], tool_calls)

    steps, state = run(graph, question("예산 얼마야?", "m_1"))

    assert steps == ["analyze", "find", "analyze", "answer"]
    assert tool_calls == [("select_metadata_with_doc_ids", ["R923"])]
    found, refused = llm.calls[1][-2:]
    assert (found.status, refused.status, refused.name) == ("success", "error", "AnswerDraft")
    assert "다른 도구 없이" in refused.content
    assert state.values["result"]["content"] == "예산은 3억 5천만 원입니다. [1]"
    assert state.values["rejected_drafts"] == []


def test_answer_is_one_of_the_tools_and_the_model_must_call_a_tool():
    bound = []

    class RecordingChatModel(ScriptedChatModel):
        def bind_tools(self, tools, **kwargs):
            bound.append((tools, kwargs))
            return self

    build_graph(InMemorySaver(), RecordingChatModel(responses=[]), make_tools([]), today=lambda: TODAY)

    # 처음 묶는 것이 agent, 다음이 answer node가 다시 쓰게 할 때의 답변 형식이다.
    (*tools, answer_tool), options = bound[0]
    # 정보를 찾는 도구는 그대로 주고, 답변 형식만 schema를 그대로 지키게(strict) 한다.
    assert [tool.name for tool in tools] == [tool.name for tool in make_tools([])]
    assert (answer_tool["function"]["name"], answer_tool["function"]["strict"]) == ("AnswerDraft", True)
    assert answer_tool["function"]["parameters"]["required"] == ["content", "citations"]
    assert options == {"tool_choice": "required"}
    assert [tool.__name__ for tool in bound[1][0]] == ["AnswerDraft"]


def test_reply_written_as_plain_text_is_checked_like_an_answer_without_citations():
    # 도구를 꼭 부르게 하므로 실제 모델에서는 없는 일이다. 번호가 있으면 출처가 없어 다시 쓰게 된다.
    graph, _ = build([AIMessage(content="예산은 3억 원입니다. [1]"), answer("공고 문서에서 근거를 찾지 못했습니다.")])

    _, state = run(graph, question("예산 얼마야?", "m_1"))

    assert state.values["result"]["content"] == "공고 문서에서 근거를 찾지 못했습니다."
    assert [draft["content"] for draft in state.values["rejected_drafts"]] == ["예산은 3억 원입니다. [1]"]


def test_wrong_tool_arguments_are_reported_to_the_model_so_it_can_retry():
    tool_calls = []
    graph, llm = build(
        [
            call("select_metadata_with_doc_ids", doc_id="R923"),  # 인자 이름이 틀림
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)),
        ],
        tool_calls,
    )

    _, state = run(graph, question("예산 얼마야?", "m_1"))

    error = llm.calls[1][-1]
    assert isinstance(error, ToolMessage) and error.status == "error"
    assert "doc_ids" in error.content and "다시" in error.content
    assert tool_calls == [("select_metadata_with_doc_ids", ["R923"])]
    assert state.values["result"]["type"] == "answer"


def test_unknown_tool_is_reported_to_the_model():
    graph, llm = build([call("select_summary_with_doc_ids", doc_ids=["R923"]), answer("모르겠습니다.")])

    run(graph, question("요약해줘", "m_1"))

    error = llm.calls[1][-1]
    assert isinstance(error, ToolMessage) and error.status == "error"
    assert "select_summary_with_doc_ids" in error.content


def test_model_is_told_todays_date_and_its_tools():
    graph, llm = build([answer("안녕하세요.")])

    run(graph, question("안녕", "m_1"))

    for messages in llm.calls:
        assert isinstance(messages[0], SystemMessage)
        assert "2026-12-19" in messages[0].content
    assert "retrieve_with_query_and_doc_ids" in llm.calls[0][0].content
    # 답변도 agent가 쓰므로 agent의 지시문에 답변 규칙이 함께 있다.
    assert "# 도구를 고르는 순서" in llm.calls[0][0].content and "# 출처(citations)" in llm.calls[0][0].content
    # 지시문은 대화에 저장하지 않는다. 날짜가 바뀌면 새 지시문을 쓴다.
    assert [type(message) for message in llm.calls[0][1:]] == [HumanMessage]


def test_follow_up_question_sees_the_earlier_question_answer_and_sources():
    tool_calls = []
    graph, llm = build(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R923"]),
            answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)),
            # 앞 질문에서 찾은 출처를 다시 인용한다.
            answer("앞에서 말씀드린 예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)),
        ],
        tool_calls,
    )
    run(graph, question("스마트 가로등 통합관제 예산 얼마야?", "m_1"))

    _, state = run(graph, question("방금 말한 예산 다시 알려줘", "m_3"))

    history = llm.calls[2][1:]
    assert [type(message) for message in history] == [HumanMessage, AIMessage, ToolMessage, AIMessage, HumanMessage]
    # agent가 AnswerDraft를 부른 message는 남지 않고 그 자리에 답변 본문이 들어간다.
    assert not history[3].tool_calls
    assert history[3].content == "예산은 3억 5천만 원입니다. [1]"
    assert state.values["result"]["citations"][0]["page"] == 12
    assert len(tool_calls) == 1


def test_saved_answer_does_not_reuse_the_id_the_provider_gave_to_another_message():
    # OpenAI가 준 id(msg_...)에 다른 내용을 담아 다시 보내면 그 id의 원래 응답과 어긋난다.
    submitted = answer("안녕하세요.")
    submitted.id = "msg_from_provider"
    graph, _ = build([submitted])

    _, state = run(graph, question("안녕", "m_1"))

    saved = state.values["messages"]
    assert [message.content for message in saved] == ["안녕", "안녕하세요."]
    assert saved[-1].id != "msg_from_provider"


def test_failed_model_call_can_be_retried_from_where_it_stopped():
    tool_calls = []
    checkpointer = InMemorySaver()
    graph, llm = build(
        [call("select_metadata_with_doc_ids", doc_ids=["R923"]), RuntimeError("timeout")], tool_calls, checkpointer=checkpointer
    )
    with pytest.raises(RuntimeError):
        run(graph, question("예산 얼마야?", "m_1"))

    llm.responses.append(answer("예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)))
    steps, state = run(graph, None)

    # 끝난 도구 호출은 다시 하지 않고 실패한 agent 호출부터 이어간다.
    assert steps == ["analyze", "answer"]
    assert len(tool_calls) == 1
    assert state.values["result"]["content"] == "예산은 3억 5천만 원입니다. [1]"


def test_new_question_after_a_failed_tool_does_not_send_a_broken_history_to_the_model():
    # 도구 호출만 남고 그 결과가 없는 기록을 그대로 보내면 OpenAI가 요청을 거절한다.
    graph, llm = build(
        [call("retrieve_with_query_and_doc_ids", query="보안"), answer("안녕하세요.")],
        failures=[RuntimeError("검색 서버 연결 실패")],
    )
    with pytest.raises(RuntimeError):
        run(graph, question("보안 요구사항 알려줘", "m_1"))

    _, state = run(graph, question("안녕", "m_2"))

    assert [type(message) for message in llm.calls[1][1:]] == [HumanMessage, HumanMessage]
    assert state.values["result"]["content"] == "안녕하세요."
