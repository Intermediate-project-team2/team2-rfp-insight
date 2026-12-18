"""docs/API.md의 예시를 그대로 옮긴 고정 응답. 공고와 계정은 모두 가상이다.

endpoint를 실제로 구현하면 해당 값을 지우고, 모두 바꾸면 이 파일과 mock.pdf를 삭제한다.
"""

from pathlib import Path

from src.schemas.auth import Consultant
from src.schemas.chat import (
    Citation,
    ConversationCreated,
    ConversationList,
    ConversationSummary,
    Message,
    MessageList,
    Status,
)
from src.schemas.documents import DocumentMetadata, DocumentSummary, SummaryItem

CONSULTANT = Consultant(consultant_id=1, name="김입찰", email="consultant1@example.com")

CONVERSATION_CREATED = ConversationCreated(conversation_id="c_7")

CONVERSATIONS = ConversationList(
    conversations=[
        ConversationSummary(
            conversation_id="c_7",
            title="스마트 가로등 사업 예산 얼마야?",
            updated_at="2026-12-19T10:13:00+09:00",
        ),
        ConversationSummary(
            conversation_id="c_5",
            title="클라우드 전환 요구하는 공고 있어?",
            updated_at="2026-12-18T16:20:00+09:00",
        ),
    ]
)

QUESTION = Message(
    message_id="m_101",
    role="user",
    type=None,
    content="스마트 가로등 사업 예산 얼마야?",
    citations=[],
    options=[],
    created_at="2026-12-19T10:00:00+09:00",
)

STATUSES = [
    Status(step="analyze", message="질문을 분석하는 중입니다"),
    Status(step="find", message="공고를 찾는 중입니다"),
    Status(step="summary", message="공고 요약을 확인하는 중입니다"),
    Status(step="search", message="공고 본문을 검색하는 중입니다"),
    Status(step="calculate", message="계산하는 중입니다"),
    Status(step="answer", message="답변을 작성하는 중입니다"),
    Status(step="verify", message="출처를 확인하는 중입니다"),
]

ANSWER = Message(
    message_id="m_102",
    role="assistant",
    type="answer",
    content="예산은 3억 5천만 원입니다. [1]",
    citations=[
        Citation(number=1, doc_id="R023", title="스마트 가로등 통합관제", page=12, quote=None)
    ],
    options=[],
    created_at="2026-12-19T10:00:05+09:00",
)

# has_more가 true이면 같은 응답이 반복되어 Frontend가 이전 page를 끝없이 요청한다.
MESSAGES = MessageList(messages=[QUESTION, ANSWER], has_more=False, is_answering=False)

# 쪽 번호만 적은 가상 문서. SUMMARY의 page(최대 40)로 이동할 수 있게 40쪽이다.
PDF_PATH = Path(__file__).with_name("mock.pdf")

METADATA = DocumentMetadata(
    doc_id="R023",
    notice_number="20261201234",
    title="스마트 가로등 통합관제",
    organization="가온시청",
    budget=350_000_000,
    published_at="2026-12-01",
    deadline_at="2027-01-05T17:00:00+09:00",
)

SUMMARY = DocumentSummary(
    items=[
        SummaryItem(label="예산", values=["350,000,000원 (VAT 포함)"], page=12),
        SummaryItem(label="사업기간", values=["계약일로부터 8개월"], page=2),
        SummaryItem(label="제출마감", values=["2027-01-05 17:00"], page=3),
        SummaryItem(label="제출방식", values=["나라장터 전자 제출"], page=5),
        SummaryItem(label="참가자격", values=[], page=None),
        SummaryItem(
            label="요구조건",
            values=["가로등 2,000개 원격 제어", "24시간 관제 화면 구축", "개인정보 암호화"],
            page=14,
        ),
        SummaryItem(label="평가방식", values=["기술 90%, 가격 10%"], page=40),
    ]
)
