"""실제 그래프로 답하는 message 전송(docs/BACKLOG.md 5단계). RFP_DATABASE_URL이 있을 때만 실행한다.

LLM만 가짜(tests/fake_llm.py)이고 도구, DB, SSE는 실제다. 실제 LLM으로 하는 확인은 BACKLOG의 TC-AGT를 직접 실행한다.
"""

import dataclasses
import re

import pytest
from fake_llm import ScriptedChatModel, answer, call, ready
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from src.agents.tools.clients import row_source_id
from src.config import ConfigurationError, load_settings
from src.main import build_agent_graph, create_app
from src.retrieval.contract import Retriever
from src.retrieval.sample_retriever import SampleRetriever

BUDGET_QUESTION = "스마트 가로등 통합관제 예산 얼마야?"
BUDGET_ANSWER = [
    call("select_rfp_with_metadata", project_name="스마트 가로등 통합관제"),
    call("select_metadata_with_doc_ids", doc_ids=["R923"]),
    ready(),
    answer("스마트 가로등 통합관제의 예산은 3억 5천만 원입니다. [1]", ("R923:budget", None)),
]


@pytest.fixture
def start(database_url, sample_documents, register, login_credentials):
    """가짜 LLM의 응답 목록을 받아, 그 LLM으로 답하는 서버에 login한 client와 LLM을 돌려주는 함수."""
    clients = []

    def start(responses: list, retriever: Retriever | None = None) -> tuple[TestClient, ScriptedChatModel]:
        """retriever를 주면 서버가 고른 검색기(가상 공고) 대신 그 검색기로 답한다."""
        llm = ScriptedChatModel(responses=responses)

        def graph_builder(checkpointer, session_factory, settings, server_retriever):
            return build_agent_graph(checkpointer, session_factory, settings, retriever or server_retriever, llm=llm)

        client = TestClient(create_app(graph_builder=graph_builder))
        client.__enter__()
        clients.append(client)
        if len(clients) == 1:
            register(login_credentials["email"], "김입찰", login_credentials["password"])
        assert client.post("/api/auth/login", json=login_credentials).status_code == 200
        return client, llm

    yield start
    for client in clients:
        client.__exit__(None, None, None)


def history(client: TestClient, conversation_id: str) -> dict:
    response = client.get(f"/api/conversations/{conversation_id}/messages")
    assert response.status_code == 200
    return response.json()


def test_tests_never_use_a_real_openai_key(fake_openai_api_key):
    assert load_settings().openai_api_key == fake_openai_api_key


def test_metadata_question_is_answered_with_the_page_and_quote_of_the_document(start, new_conversation, ask):
    # TC-AGT-02
    client, llm = start(list(BUDGET_ANSWER))
    conversation_id = new_conversation(client)

    events = ask(client, conversation_id, BUDGET_QUESTION)

    assert [(event, data.get("step")) for event, data in events[1:-1]] == [
        ("status", "analyze"),
        ("status", "find"),
        ("status", "analyze"),
        ("status", "find"),
        ("status", "analyze"),
        ("status", "answer"),
    ]
    result = events[-1][1]
    assert events[-1][0] == "result"
    assert (result["type"], result["content"]) == ("answer", "스마트 가로등 통합관제의 예산은 3억 5천만 원입니다. [1]")
    assert result["citations"] == [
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
    assert history(client, conversation_id)["messages"][-1] == result
    assert llm.responses == []


def test_body_question_is_answered_with_a_quote_from_the_chunk(start, new_conversation, ask):
    # TC-AGT-01
    client, _ = start(
        [
            call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]),
            ready(),
            answer(
                "- 개인정보는 암호화해 저장해야 합니다. [1]\n- 관리자 접속에는 2단계 인증을 적용해야 합니다. [2]",
                ("R923#0006", "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."),
                ("R923#0007", "관리자 계정은 2단계 인증을 적용하여야 한다."),
            ),
        ]
    )

    events = ask(client, new_conversation(client), "스마트 가로등 통합관제 보안 요구사항 정리해줘")

    assert [(c["doc_id"], c["page"], c["quote"]) for c in events[-1][1]["citations"]] == [
        ("R923", 31, "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."),
        ("R923", 32, "관리자 계정은 2단계 인증을 적용하여야 한다."),
    ]


def test_answer_cites_the_page_of_the_chunk_found_in_chroma(start, new_conversation, ask):
    # BACKLOG 9단계. 가상 공고 대신 Chroma 검색기를 넣어도 도구와 그래프를 고치지 않고 같은 출처가 나온다.
    from src.embeddings.demo_embeddings import DemoEmbeddings
    from src.retrieval.chroma_retriever import ChromaRetriever
    from src.vectorstore.documents import structure_documents
    from src.vectorstore.memory import build_store

    rows = [
        dict(chunk_id="R923#0040", doc_id="R923", org="가온시청", biz="스마트 가로등 통합관제", method="structure_v2",
             text="[가온시청 | 스마트 가로등 통합관제]\n제안서 평가는 기술 80점, 가격 20점으로 한다.",
             pages=[44, 45], page_start=44, page_end=45),
    ]
    retriever = ChromaRetriever(build_store(structure_documents(rows, "structure_v2"), DemoEmbeddings()))
    client, llm = start(
        [
            call("retrieve_with_query_and_doc_ids", query="평가 배점", doc_ids=["R923"]),
            ready(),
            answer("기술 80점, 가격 20점으로 평가합니다. [1]", ("R923#0040", "제안서 평가는 기술 80점, 가격 20점으로 한다.")),
        ],
        retriever=retriever,
    )

    events = ask(client, new_conversation(client), "스마트 가로등 통합관제 평가 배점은?")

    assert events[-1][1]["citations"] == [
        {"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": 44,
         "quote": "제안서 평가는 기술 80점, 가격 20점으로 한다.", "client_id": None, "field": None},
    ]
    # LLM이 받은 검색 결과에는 색인용 머리말 없이 본문과 쪽 범위가 있다.
    found = llm.calls[1][-1].content
    assert '"page_start": 44' in found and '"page_end": 45' in found
    assert "[가온시청 | 스마트 가로등 통합관제]" not in found


def test_answer_from_a_parent_chunk_cites_the_page_of_the_quote(start, new_conversation, ask):
    # child로 찾아도 LLM은 parent 본문을 받고, 인용문이 child 밖에 있어도 parent의 spans로 그 쪽을 찾는다.
    from src.retrieval.chroma_retriever import ParentChildRetriever
    from src.retrieval.contract import RetrievedChunk

    first, second = "제안서 평가는 기술 80점, 가격 20점으로 한다.", "기술 점수가 68점 미만이면 협상에서 제외한다."
    parent = RetrievedChunk(chunk_id="R923#0040", doc_id="R923", text=f"{first}\n\n{second}", page_start=44, page_end=45,
                            score=0, spans=[("", 44, 100, 100 + len(first)), ("\n\n", 45, 0, len(second))])

    class Children:
        async def retrieve(self, query, doc_ids=None, top_k=4):
            return [parent.model_copy(update={"chunk_id": "R923#0040:c0001", "text": first, "page_end": 44, "score": 0.9})]

    client, llm = start(
        [
            call("retrieve_with_query_and_doc_ids", query="평가 배점", doc_ids=["R923"]),
            ready(),
            answer("기술 점수가 68점 미만이면 협상에서 제외합니다. [1]", ("R923#0040", second)),
        ],
        retriever=ParentChildRetriever(Children(), {"R923#0040:c0001": parent}, candidate_k=20),
    )

    events = ask(client, new_conversation(client), "스마트 가로등 통합관제 협상 기준은?")

    citation, = events[-1][1]["citations"]
    assert (citation["doc_id"], citation["page"], citation["quote"]) == ("R923", 45, second)
    assert second in llm.calls[1][-1].content


# 고객사 하위 행의 source_id는 그 행의 글로 만든다(row_source_id).
YOON = (
    "이름: 윤태호, 역할: PM, 기술등급: 특급, 입사일: 2019-03-01, 정규직: 예, "
    '경력: [{"field": "ISP", "years": null, "project_cnt": 3}], 투입 가능일: 제약 없음'
)
GROUPWARE = "실적: 그룹웨어 구축, 분류: 그룹웨어, 계약 금액(원): 420,000,000, 지분율(%): 100, 완료일: 2023-06-30, 하도급: 아니오"


def test_client_question_is_answered_with_the_row_of_the_profile(start, sample_clients, new_conversation, ask):
    # TC-CLT-03. 이름으로 고객사를 찾고 프로필을 조회해, 그 행을 출처로 붙인다.
    client, llm = start(
        [
            call("select_clients_with_profile", name="나루컨설팅"),
            call("select_profile_with_client_ids", client_ids=["C002"]),
            ready(),
            answer(
                "나루컨설팅은 서울에 있는 소기업입니다. [1] 윤태호 PM은 2019년 3월 1일에 입사한 특급기술자입니다. [2]",
                ("C002", None),
                (row_source_id("C002", "staff", YOON), None),
            ),
        ]
    )
    conversation_id = new_conversation(client)

    events = ask(client, conversation_id, "나루컨설팅의 윤태호 PM 등급이랑 입사일 알려줘")

    assert events[1:-1] == [
        ("status", {"step": "analyze", "message": "질문을 분석하는 중입니다"}),
        ("status", {"step": "client", "message": "고객사 정보를 확인하는 중입니다"}),
        ("status", {"step": "analyze", "message": "질문을 분석하는 중입니다"}),
        ("status", {"step": "client", "message": "고객사 정보를 확인하는 중입니다"}),
        ("status", {"step": "analyze", "message": "질문을 분석하는 중입니다"}),
        ("status", {"step": "answer", "message": "답변을 작성하는 중입니다"}),
    ]
    result = events[-1][1]
    assert result["citations"] == [
        {
            "number": 1,
            "doc_id": None,
            "title": "나루컨설팅",
            "page": None,
            "quote": "고객사 번호: C002, 고객사: 나루컨설팅, 주력 사업: ISP 컨설팅, 기업 규모: 소기업, 본점 소재지: 서울, "
            "상호출자제한기업집단 소속: 아니오, 부정당 제재 종료일: 제재 없음, 선호 분야: ISP·ISMP, 선호 최소 예산(원): 100,000,000",
            "client_id": "C002",
            "field": "clients",
        },
        {
            "number": 2,
            "doc_id": None,
            "title": "나루컨설팅",
            "page": None,
            "quote": YOON,
            "client_id": "C002",
            "field": "staff",
        },
    ]
    # 고객사 출처도 대화 기록에 그대로 남는다.
    assert history(client, conversation_id)["messages"][-1] == result
    # 이름으로 찾은 결과에서 LLM이 client_id를 읽을 수 있다.
    assert '"client_id": "C002"' in llm.calls[1][-1].content


def test_notice_requirement_and_client_profile_are_cited_in_one_answer(start, sample_clients, new_conversation, ask):
    # TC-CLT-05 ~ 08의 모양. 공고 본문과 고객사 프로필을 함께 보고 답하면 두 종류의 출처가 한 답변에 붙는다.
    client, _ = start(
        [
            call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]),
            call("select_clients_with_profile", qualification_type="소프트웨어사업자", project_tags=["그룹웨어"]),
            ready(),
            answer(
                "공고는 개인정보 암호화를 요구합니다. [1] 가람웨어는 그룹웨어 구축 실적이 있습니다. [2]",
                ("R923#0006", "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."),
                (row_source_id("C001", "projects", GROUPWARE), None),
            ),
        ]
    )

    events = ask(client, new_conversation(client), "스마트 가로등 통합관제에 그룹웨어 실적이 있는 고객사가 참여할 수 있어?")

    assert [data["step"] for _, data in events[1:-1]] == ["analyze", "search", "analyze", "client", "analyze", "answer"]
    assert [(c["doc_id"], c["page"], c["client_id"], c["field"], c["title"]) for c in events[-1][1]["citations"]] == [
        ("R923", 31, None, None, "스마트 가로등 통합관제"),
        (None, None, "C001", "projects", "가람웨어"),
    ]
    assert events[-1][1]["citations"][1]["quote"] == GROUPWARE


def test_value_from_the_procurement_site_is_answered_without_a_citation(start, new_conversation, ask):
    # TC-AGT-11. 가짜 LLM이므로 문구를 쓰는지는 확인할 수 없고, 도구가 문구를 주는 것과 출처 없는 답변이 저장되는 것을 본다.
    client, llm = start(
        [
            call("select_metadata_with_doc_ids", doc_ids=["R952"]),
            call("retrieve_with_query_and_doc_ids", query="제출 마감", doc_ids=["R952"]),
            ready(),
            answer("제출 마감은 2027년 1월 20일 10시입니다. 나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다."),
        ]
    )

    events = ask(client, new_conversation(client), "공공도서관 통합예약시스템 마감 언제야?")

    assert "나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다." in llm.calls[1][-1].content
    assert events[-1][1]["citations"] == []


def test_follow_up_question_is_answered_in_the_same_conversation(start, new_conversation, ask):
    # TC-AGT-09
    client, llm = start(
        [
            *BUDGET_ANSWER,
            call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]),
            ready(),
            answer("개인정보는 암호화해 저장해야 합니다. [1]", ("R923#0006", "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.")),
        ]
    )
    conversation_id = new_conversation(client)
    ask(client, conversation_id, BUDGET_QUESTION)

    events = ask(client, conversation_id, "그 사업 보안 요구사항은?")

    # 두 번째 질문의 첫 LLM 호출이 앞 질문과 답변을 함께 받는다.
    earlier = [message.content for message in llm.calls[4]]
    assert BUDGET_QUESTION in earlier and "스마트 가로등 통합관제의 예산은 3억 5천만 원입니다. [1]" in earlier
    assert events[-1][1]["citations"][0]["page"] == 31


def test_failed_answer_can_be_retried_with_the_same_question(start, new_conversation, ask, caplog):
    # TC-AGT-10, TC-HIS-04, TC-MSG-07
    client, llm = start([RuntimeError("Incorrect API key provided: sk-proj-secret")])
    conversation_id = new_conversation(client)

    with caplog.at_level("ERROR"):
        failed = ask(client, conversation_id, "안녕")

    assert failed[-1] == ("error", {"code": "AGENT_FAILED", "message": "답변을 만들지 못했습니다. 다시 시도해 주세요."})
    assert "sk-proj-secret" not in caplog.text
    after_failure = history(client, conversation_id)
    assert [m["role"] for m in after_failure["messages"]] == ["user"]
    assert after_failure["is_answering"] is False

    llm.responses.extend([ready(), answer("안녕하세요. 궁금한 공고를 말씀해 주세요.")])
    retried = ask(client, conversation_id, "안녕")

    assert retried[0][1]["message_id"] == failed[0][1]["message_id"]
    assert (retried[-1][0], retried[-1][1]["type"]) == ("result", "answer")
    assert retried[-1][1]["citations"] == []


def test_answer_survives_a_server_restart_and_the_next_question_continues(start, new_conversation, ask):
    client, _ = start(list(BUDGET_ANSWER))
    conversation_id = new_conversation(client)
    ask(client, conversation_id, BUDGET_QUESTION)

    restarted, llm = start([ready(), answer("앞에서 말씀드린 예산은 3억 5천만 원입니다. [1]", ("R923:budget", None))])
    events = ask(restarted, conversation_id, "방금 말한 예산 다시 알려줘")

    # 대화와 출처가 PostgreSQL의 checkpoint에 남아 있다.
    assert BUDGET_QUESTION in [message.content for message in llm.calls[0]]
    assert events[-1][1]["citations"][0]["page"] == 12


def test_real_model_is_built_from_settings_when_none_is_given(with_sessions):
    async def work(session_factory):
        graph = build_agent_graph(InMemorySaver(), session_factory, load_settings(), SampleRetriever())
        return graph.get_graph().nodes.keys()

    assert {"agent", "tools", "answer"} <= set(with_sessions(work))


def test_graph_is_not_built_without_the_key_of_the_configured_provider(with_sessions):
    settings = dataclasses.replace(load_settings(), openai_api_key=None)

    async def work(session_factory):
        return build_agent_graph(InMemorySaver(), session_factory, settings, SampleRetriever())

    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        with_sessions(work)


def test_status_messages_no_longer_include_summary(start, new_conversation, ask):
    from typing import get_args

    from src.agents.state import Step
    from src.schemas.chat import STATUS_MESSAGES

    assert get_args(Step) == ("analyze", "find", "client", "search", "calculate", "answer", "verify")
    assert set(STATUS_MESSAGES) == set(get_args(Step))
