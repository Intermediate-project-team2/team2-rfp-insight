"""그래프와 chat_service 사이의 약속. mock 그래프와 5단계의 실제 그래프가 같은 형식을 쓴다.

- 질문: {"messages": [HumanMessage(content, id="m_101")], "result": None}으로 시작한다.
- 진행 상태: node가 send_status("find")를 부르면 chat_service가 status event로 보낸다.
- 답변: 그래프가 끝났을 때 state의 result. answer 또는 abstain.
- 되묻기: interrupt(Clarification)으로 멈춘다. 사용자의 다음 message가 그 답이 된다(Command(resume=content)).
"""

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.config import get_stream_writer
from langgraph.graph.message import add_messages

Step = Literal["analyze", "find", "summary", "search", "calculate", "answer", "verify"]


class Citation(TypedDict):
    number: int
    doc_id: str
    title: str
    page: int | None
    quote: str | None


class AgentResult(TypedDict):
    type: Literal["answer", "abstain"]
    content: str
    citations: list[Citation]


class Clarification(TypedDict):
    content: str
    options: list[str]


class AgentState(TypedDict, total=False):
    # 같은 id의 message는 다시 넣어도 하나만 남는다. 재시도한 질문이 두 번 쌓이지 않는다.
    messages: Annotated[list[AnyMessage], add_messages]
    result: AgentResult | None


def send_status(step: Step) -> None:
    """node 안에서 부른다. 그래프를 stream_mode="custom"으로 실행한 쪽이 {"step": ...}을 받는다."""
    get_stream_writer()({"step": step})
