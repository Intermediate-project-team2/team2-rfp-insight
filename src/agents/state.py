"""그래프와 chat_service 사이의 약속. 실제 그래프(graph.py)와 테스트용 mock 그래프(tests/mock_graph.py)가 같은 형식을 쓴다.

- 질문: {"messages": [HumanMessage(content, id="m_101")], "result": None}으로 시작한다.
- 출처: 도구가 찾은 근거는 sources에 쌓인다. 같은 conversation의 다음 질문에서도 다시 인용할 수 있다.
- 진행 상태: node가 send_status("find")를 부르면 chat_service가 status event로 보낸다.
- 답변: 그래프가 끝났을 때 state의 result. answer 또는 abstain.
- 되묻기: interrupt(Clarification)으로 멈춘다. 사용자의 다음 message가 그 답이 된다(Command(resume=content)).
"""

from typing import Annotated, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.config import get_stream_writer
from langgraph.graph.message import add_messages

from src.retrieval.contract import Span

# verify는 BACKLOG 6단계부터 보낸다. client는 고객사 도구(BACKLOG 14단계)를 부를 때 보낸다.
Step = Literal["analyze", "find", "client", "search", "calculate", "answer", "verify"]


class Citation(TypedDict):
    """답변의 출처 하나. 공고 문서를 가리키면 doc_id가, 고객사 프로필을 가리키면 client_id와 field가 있다."""

    number: int
    doc_id: str | None
    # 공고는 사업명, 고객사 프로필은 고객사 이름
    title: str
    page: int | None
    quote: str | None
    client_id: str | None
    # clients(회사 기본값), qualifications, projects, staff 중 하나
    field: str | None


class Source(TypedDict):
    """도구가 찾은 근거 하나. answer node가 LLM이 고른 source_id를 Citation으로 바꿀 때 쓴다.

    doc_id, title, page는 여기 있는 값만 쓰므로 LLM이 지어낼 수 없다.
    """

    # 공고 자체는 "R023", metadata 값은 "R023:budget", 본문 chunk는 "R023#0006"
    # 고객사의 회사 기본값은 "C001", 자격·실적·인력의 한 행은 "C001:projects:9f3a1c2e"(끝은 그 행의 글의 해시)
    source_id: str
    # 고객사 프로필에서 나온 근거는 공고 문서가 없으므로 None이다.
    doc_id: str | None
    # 공고는 사업명, 고객사 프로필은 고객사 이름
    title: str
    # 공고 자체를 가리키는 출처는 위치가 없다. 본문 chunk는 시작 page이고, 인용문이 있는 page는 answer node가 spans로 찾는다.
    page: int | None
    # metadata 값이면 그 근거 원문, 본문이면 chunk 전체
    text: str | None
    # True면 text가 그대로 quote다(metadata 값, 고객사 프로필). False면 LLM이 text에서 문장을 고른다.
    quote_is_text: bool
    # 본문 chunk만 있다. text를 이루는 조각의 (구분자, page, 시작, 끝). checkpoint에서 읽으면 tuple이 list로 바뀐다.
    # 이 값이 생기기 전에 저장된 출처에는 없다.
    spans: NotRequired[list[Span]]
    # 고객사 프로필에서 나온 근거에만 있다. 이 key가 없던 때 저장한 checkpoint도 읽으므로 없을 수 있다.
    # field는 clients(회사 기본값), qualifications, projects, staff 중 하나다.
    client_id: NotRequired[str | None]
    field: NotRequired[str | None]


class AgentResult(TypedDict):
    type: Literal["answer", "abstain"]
    content: str
    citations: list[Citation]


class RejectedDraft(TypedDict):
    """번호나 출처가 틀려 버린 답변. 왜 틀렸는지 나중에 확인하려고 checkpoint에 남긴다."""

    reason: str
    content: str
    # LLM이 citations에 적은 source_id. 순서도 그대로다.
    source_ids: list[str]


class Clarification(TypedDict):
    content: str
    options: list[str]


def merge_sources(old: dict[str, Source] | None, new: dict[str, Source] | None) -> dict[str, Source]:
    return {**(old or {}), **(new or {})}


class AgentState(TypedDict, total=False):
    # 같은 id의 message는 다시 넣어도 하나만 남는다. 재시도한 질문이 두 번 쌓이지 않는다.
    messages: Annotated[list[AnyMessage], add_messages]
    result: AgentResult | None
    # source_id → Source. 지우지 않고 쌓는다.
    sources: Annotated[dict[str, Source], merge_sources]
    # 마지막 answer가 다시 쓴 답변. 한 번에 맞았으면 빈 리스트다.
    rejected_drafts: list[RejectedDraft]


def send_status(step: Step) -> None:
    """node 안에서 부른다. 그래프를 stream_mode="custom"으로 실행한 쪽이 {"step": ...}을 받는다."""
    get_stream_writer()({"step": step})
