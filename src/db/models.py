"""앱 테이블 정의. 구조를 바꾸면 src/db/migrations/versions/에 revision을 함께 추가한다(docs/development.md)."""

from datetime import date, datetime, time
from typing import Literal, TypedDict, get_args

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# constraint에 이름이 있어야 revision에서 이름으로 지우고 바꿀 수 있다.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Consultant(Base):
    __tablename__ = "consultants"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # 앞뒤 공백을 지우고 소문자로 저장한다. login할 때도 같은 방식으로 바꿔 비교한다.
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"

    # API와 LangGraph thread_id에서는 c_{id}로 쓴다.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    consultant_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("consultants.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        CheckConstraint("type IN ('answer', 'clarification', 'abstain')", name="type"),
        # user message에는 type이 없고 assistant message에는 반드시 있다.
        CheckConstraint("(role = 'user') = (type IS NULL)", name="type_only_for_assistant"),
        # 지난 message 조회: conversation 안에서 id 역순으로 읽는다.
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
    )

    # API에서는 m_{id}로 쓴다. 커지는 순서가 대화 순서이고 before cursor의 기준이다.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))
    type: Mapped[str | None] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    # API의 Citation 목록 그대로. 답변 당시의 사업명을 함께 남긴다.
    citations: Mapped[list[dict]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    options: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(Base):
    """공고 한 건의 metadata. 컬럼 이름은 데이터 파트의 CSV 열 이름과 같다(docs/API.md의 metadata 조회)."""

    __tablename__ = "documents"

    # R023 형식. 데이터 파트가 정한 값을 그대로 쓴다.
    doc_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # 내용이 같은 다른 공고. 두 공고 모두 저장하고 여기에 원래 공고를 적는다.
    duplicate_of: Mapped[str | None] = mapped_column(Text, ForeignKey("documents.doc_id"))
    # NFC로 저장한다. PDF를 찾는 기준이다.
    file_name: Mapped[str] = mapped_column(Text, unique=True)
    agency: Mapped[str] = mapped_column(Text)
    project_name: Mapped[str] = mapped_column(Text)
    # 값 하나. 컨설팅·PMC처럼 가운뎃점이 있어도 나누지 않는다.
    category: Mapped[str] = mapped_column(Text)
    domain: Mapped[list[str]] = mapped_column(ARRAY(Text))
    tech_tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    keywords: Mapped[list[str]] = mapped_column(ARRAY(Text))
    budget_krw: Mapped[int | None] = mapped_column(BigInteger)
    budget_type: Mapped[str | None] = mapped_column(Text)
    vat_included: Mapped[bool | None] = mapped_column(Boolean)
    # *_page는 PDF page 번호(1부터)다.
    budget_page: Mapped[int | None] = mapped_column(Integer)
    budget_quote: Mapped[str | None] = mapped_column(Text)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    duration_basis: Mapped[str | None] = mapped_column(Text)
    duration_text: Mapped[str | None] = mapped_column(Text)
    duration_page: Mapped[int | None] = mapped_column(Integer)
    # 마감은 KST다. 날짜만 아는 마감은 time이 없고, raw는 CSV의 bid_deadline 값 그대로다.
    bid_deadline_date: Mapped[date | None] = mapped_column(Date)
    bid_deadline_time: Mapped[time | None] = mapped_column(Time)
    bid_deadline_raw: Mapped[str | None] = mapped_column(Text)
    deadline_page: Mapped[int | None] = mapped_column(Integer)
    deadline_quote: Mapped[str | None] = mapped_column(Text)
    deadline_source: Mapped[str | None] = mapped_column(Text)
    notice_no: Mapped[str | None] = mapped_column(Text)
    notice_date: Mapped[date | None] = mapped_column(Date)


# 고객사 프로필(BACKLOG 14단계). 값은 공고 문서의 표기대로 한글로 저장한다.
# 컬럼의 info는 CSV 적재(src/services/client_service.py)와 도구(src/agents/tools/clients.py)가 함께 읽는다.
#   label: 출처의 quote에 쓰는 이름, when_null: 값이 null일 때 quote에 쓰는 말(없으면 quote에서 뺀다)
#   choices: 넣을 수 있는 값, pattern과 example: 값의 형식과 그 예, schema: JSON 값의 형식
# 컬럼을 추가할 때는 여기와 revision, CSV의 열만 고치면 적재와 조회에 반영된다.
CompanySize = Literal["소기업", "중기업", "중견기업", "대기업"]
Region = Literal[
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
    "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
]
QualificationType = Literal["소프트웨어사업자", "정보통신공사업", "직접생산확인"]
# 낮은 등급부터 적는다. 순서가 검색의 '이 등급 이상' 기준이다.
Grade = Literal["초급", "중급", "고급", "특급"]


class Experience(TypedDict):
    """client_staff.experience의 항목 하나. 모르는 값은 null로 둔다."""

    field: str
    years: int | None
    # 기간 제한 없이 수행한 사업 수
    project_cnt: int | None


class Client(Base):
    __tablename__ = "clients"

    # C001 형식
    client_id: Mapped[str] = mapped_column(
        Text, primary_key=True, info={"label": "고객사 번호", "pattern": r"C\d{3}", "example": "C001"}
    )
    name: Mapped[str] = mapped_column(Text, unique=True, info={"label": "고객사"})
    business: Mapped[str] = mapped_column(Text, info={"label": "주력 사업"})
    company_size: Mapped[str] = mapped_column(Text, info={"label": "기업 규모", "choices": get_args(CompanySize)})
    # 본점 소재지. 시·도의 짧은 이름
    region: Mapped[str] = mapped_column(Text, info={"label": "본점 소재지", "choices": get_args(Region)})
    is_large_group: Mapped[bool] = mapped_column(Boolean, info={"label": "상호출자제한기업집단 소속"})
    # 부정당업자 제재가 끝나는 날. 제재가 없으면 null
    sanctioned_until: Mapped[date | None] = mapped_column(
        Date, info={"label": "부정당 제재 종료일", "when_null": "제재 없음"}
    )
    capabilities: Mapped[list[str]] = mapped_column(ARRAY(Text), info={"label": "보유 기술"})
    # documents의 domain, category 값과 글자가 같다. select_rfp_with_metadata의 인자로 그대로 쓴다.
    preferred_fields: Mapped[list[str]] = mapped_column(ARRAY(Text), info={"label": "선호 분야"})
    preferred_regions: Mapped[list[str]] = mapped_column(
        ARRAY(Text), info={"label": "선호 지역", "choices": get_args(Region)}
    )
    min_budget_krw: Mapped[int | None] = mapped_column(BigInteger, info={"label": "선호 최소 예산(원)"})

    # 하위 행은 CSV에 적힌 순서(id 순)로 읽는다. 출처의 순번(C001:projects:2)이 이 순서다.
    qualifications: Mapped[list["ClientQualification"]] = relationship(
        order_by="ClientQualification.id", lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )
    projects: Mapped[list["ClientProject"]] = relationship(
        order_by="ClientProject.id", lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )
    staff: Mapped[list["ClientStaff"]] = relationship(
        order_by="ClientStaff.id", lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )


class ClientQualification(Base):
    """면허, 신고, 직접생산확인. 직접생산확인은 세부품명번호마다 한 행이다."""

    __tablename__ = "client_qualifications"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    client_id: Mapped[str] = mapped_column(Text, ForeignKey("clients.client_id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(Text, info={"label": "자격", "choices": get_args(QualificationType)})
    # 업종코드(1468, 0036) 또는 세부품명번호(8111159901). 앞자리 0이 있어 글자로 저장한다.
    code: Mapped[str] = mapped_column(Text, info={"label": "코드"})
    valid_from: Mapped[date | None] = mapped_column(Date, info={"label": "유효 시작일"})
    valid_to: Mapped[date | None] = mapped_column(Date, info={"label": "유효 종료일"})


class ClientProject(Base):
    """수행 실적 한 건."""

    __tablename__ = "client_projects"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    client_id: Mapped[str] = mapped_column(Text, ForeignKey("clients.client_id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text, info={"label": "실적"})
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), info={"label": "분류"})
    amount_krw: Mapped[int] = mapped_column(BigInteger, info={"label": "계약 금액(원)"})
    share_pct: Mapped[int | None] = mapped_column(Integer, info={"label": "지분율(%)"})
    contracted_on: Mapped[date | None] = mapped_column(Date, info={"label": "계약일"})
    completed_on: Mapped[date | None] = mapped_column(Date, info={"label": "완료일"})
    is_subcontract: Mapped[bool | None] = mapped_column(Boolean, info={"label": "하도급"})


class ClientStaff(Base):
    """인력 한 명."""

    __tablename__ = "client_staff"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    client_id: Mapped[str] = mapped_column(Text, ForeignKey("clients.client_id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text, info={"label": "이름"})
    role: Mapped[str] = mapped_column(Text, info={"label": "역할"})
    grade: Mapped[str] = mapped_column(Text, info={"label": "기술등급", "choices": get_args(Grade)})
    joined_on: Mapped[date | None] = mapped_column(Date, info={"label": "입사일"})
    is_regular: Mapped[bool | None] = mapped_column(Boolean, info={"label": "정규직"})
    # 빈 목록은 경력이 없다는 뜻이고, null은 프로필에 적지 않았다는 뜻이다.
    experience: Mapped[list[Experience] | None] = mapped_column(JSONB, info={"label": "경력", "schema": list[Experience]})
    # 투입할 수 있게 되는 날. null이면 다른 사업에 묶여 있지 않다.
    available_from: Mapped[date | None] = mapped_column(Date, info={"label": "투입 가능일", "when_null": "제약 없음"})
