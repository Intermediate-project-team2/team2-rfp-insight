"""PostgreSQL 조회와 저장. service와 에이전트 도구가 같은 함수를 쓴다. commit은 부르는 쪽이 한다."""

import calendar
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import reduce
from operator import add
from typing import Literal, get_args

from sqlalchemy import ColumnElement, Float, Integer, case, delete, exists, func, literal, null, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.db.models import (
    Client,
    ClientProject,
    ClientQualification,
    ClientStaff,
    Consultant,
    Conversation,
    Document,
    Grade,
    Message,
)

# 검색 조건으로 받는 값의 상한. 넘는 값은 DB에 보내기 전에 도구의 인자 검사에서 거른다.
# BIGINT 컬럼(예산, 계약 금액)과 비교할 수 있는 가장 큰 값
MAX_BIGINT = 2**63 - 1
# 개월 수(사업기간, 재직 기간). 100년이다.
MAX_MONTHS = 1200


async def get_consultant(session: AsyncSession, consultant_id: int) -> Consultant | None:
    return await session.get(Consultant, consultant_id)


async def get_consultant_by_email(session: AsyncSession, email: str) -> Consultant | None:
    return await session.scalar(select(Consultant).where(Consultant.email == email))


async def add_consultant(session: AsyncSession, email: str, name: str, password_hash: str) -> Consultant:
    consultant = Consultant(email=email, name=name, password_hash=password_hash)
    session.add(consultant)
    await session.flush()
    return consultant


async def add_conversation(session: AsyncSession, consultant_id: int) -> Conversation:
    conversation = Conversation(consultant_id=consultant_id)
    session.add(conversation)
    await session.flush()
    return conversation


async def get_conversation(session: AsyncSession, conversation_id: int, consultant_id: int) -> Conversation | None:
    """다른 consultant의 conversation은 없는 것으로 본다."""
    return await session.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.consultant_id == consultant_id)
    )


@dataclass(frozen=True)
class ConversationOverview:
    id: int
    title: str  # 첫 질문 전체. 자르거나 고치지 않는다.
    updated_at: datetime  # 마지막 message 시각


async def list_conversations(session: AsyncSession, consultant_id: int, *, limit: int) -> list[ConversationOverview]:
    """message가 있는 conversation을 마지막 message가 최신인 것부터 limit건. 첫 message는 항상 질문이다."""
    ends = (
        select(
            Message.conversation_id,
            func.min(Message.id).label("first_id"),
            func.max(Message.id).label("last_id"),
        )
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.consultant_id == consultant_id)
        .group_by(Message.conversation_id)
        .order_by(func.max(Message.id).desc())
        .limit(limit)
        .subquery()
    )
    first, last = aliased(Message), aliased(Message)
    rows = await session.execute(
        select(ends.c.conversation_id, first.content, last.created_at)
        .join(first, first.id == ends.c.first_id)
        .join(last, last.id == ends.c.last_id)
        .order_by(ends.c.last_id.desc())
    )
    return [ConversationOverview(*row) for row in rows]


async def add_message(
    session: AsyncSession,
    conversation_id: int,
    *,
    role: str,
    content: str,
    type: str | None = None,
    citations: list[dict] | None = None,
    options: list[str] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        type=type,
        content=content,
        citations=citations or [],
        options=options or [],
    )
    session.add(message)
    await session.flush()
    return message


async def get_message(session: AsyncSession, conversation_id: int, message_id: int) -> Message | None:
    return await session.scalar(
        select(Message).where(Message.id == message_id, Message.conversation_id == conversation_id)
    )


async def get_last_message(session: AsyncSession, conversation_id: int) -> Message | None:
    messages = await list_messages(session, conversation_id, before=None, limit=1)
    return messages[0] if messages else None


async def list_messages(session: AsyncSession, conversation_id: int, *, before: int | None, limit: int) -> list[Message]:
    """최신 message부터 limit건. before가 있으면 그 message보다 오래된 것만."""
    query = select(Message).where(Message.conversation_id == conversation_id)
    if before is not None:
        query = query.where(Message.id < before)
    return list(await session.scalars(query.order_by(Message.id.desc()).limit(limit)))


async def get_document(session: AsyncSession, doc_id: str) -> Document | None:
    return await session.get(Document, doc_id)


async def get_documents(session: AsyncSession, doc_ids: list[str]) -> list[Document]:
    """doc_id 순서로 반환한다. 없는 doc_id는 건너뛴다."""
    query = select(Document).where(Document.doc_id.in_(doc_ids)).order_by(Document.doc_id)
    return list(await session.scalars(query))


async def upsert_documents(session: AsyncSession, rows: list[dict]) -> None:
    """없는 공고는 추가하고 있는 공고는 모든 값을 바꾼다. rows의 key는 Document의 컬럼 이름이다.

    한 문장으로 실행하므로 duplicate_of가 같은 rows의 뒤쪽 공고를 가리켜도 된다.
    """
    statement = insert(Document).values(rows)
    columns = [column.name for column in Document.__table__.columns if not column.primary_key]
    replaced = {name: statement.excluded[name] for name in columns}
    await session.execute(statement.on_conflict_do_update(index_elements=[Document.doc_id], set_=replaced))


DocumentSort = Literal["relevance", "budget_desc", "budget_asc", "deadline_asc", "deadline_desc"]


@dataclass(frozen=True)
class DocumentMatch:
    document: Document
    # 0.0~1.0. 그 조건을 주지 않았으면 None이다.
    agency_similarity: float | None
    project_name_similarity: float | None
    # 들어 있는 keyword 수. keywords를 주지 않았으면 None이다.
    keyword_matches: int | None


@dataclass(frozen=True)
class DocumentSearchResult:
    matches: list[DocumentMatch]
    # 조건에 맞는 전체 건수. matches는 그중 limit건이다.
    total: int
    # 다른 조건에는 맞지만, 범위 조건이나 정렬에 쓴 값(예산, 사업기간, 마감)이 비어 있어 빠진 건수.
    missing: int


def _compact(text: str) -> str:
    """띄어쓰기, 문장부호, 대소문자의 차이를 없앤다. _compact_column과 같은 결과여야 한다."""
    return re.sub(r"[\W_]+", "", text.lower())


def _compact_column(column: ColumnElement) -> ColumnElement:
    return func.regexp_replace(func.lower(column), "[^[:alnum:]]+", "", "g")


def _name_similarity(name: str, column: ColumnElement) -> ColumnElement:
    """name이 column의 이름과 얼마나 비슷한지 0.0~1.0으로 계산한다. 그대로 들어 있으면 1.0이다.

    아니면 두 값을 평균한다. 계산식과 기준값(min_name_similarity)을 정한 근거는 docs/development.md에 있다.
    - 낱말별: name의 낱말마다 column에 들어 있으면 1.0, 아니면 pg_trgm의 word_similarity. 그 평균.
      "강릉어선안전국 상황관제 구축"처럼 낱말이 조금씩 다른 이름을 찾는다.
    - 전체: name 전체의 word_similarity. 띄어쓰기를 없앤 것과 그대로 둔 것 중 큰 값.
      "구축", "시스템"처럼 흔한 낱말만 같은 공고의 점수를 낮춘다.
    """
    compact_column = _compact_column(column)
    lowered_column = func.lower(column)
    words = [word for word in name.lower().split() if _compact(word)]
    by_word = reduce(
        add,
        [
            case((func.strpos(compact_column, _compact(word)) > 0, 1.0), else_=func.word_similarity(word, lowered_column))
            for word in words
        ],
    ) / len(words)
    whole = func.greatest(
        func.word_similarity(_compact(name), compact_column), func.word_similarity(name.lower(), lowered_column)
    )
    contained = func.strpos(compact_column, _compact(name)) > 0
    return case((contained, 1.0), else_=((by_word + whole) / 2).cast(Float))


async def search_documents(
    session: AsyncSession,
    *,
    min_name_similarity: float,
    agency: str | None = None,
    project_name: str | None = None,
    keywords: Sequence[str] = (),
    category: str | None = None,
    domain: str | None = None,
    budget_min: int | None = None,
    budget_max: int | None = None,
    duration_days_min: int | None = None,
    duration_days_max: int | None = None,
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    sort: DocumentSort = "relevance",
    limit: int = 10,
) -> DocumentSearchResult:
    """조건에 맞는 공고를 찾는다. duplicate_of가 있는 공고는 항상 뺀다.

    - agency, project_name: 비슷한 이름. 둘을 함께 주면 하나만 비슷해도 찾고, 둘 다 비슷한 공고를 앞에 둔다.
      agency는 사업명에서도 찾는다. 기관처럼 부르는 이름이 사업명에만 있는 공고가 있다.
    - keywords: 사업명, keywords, domain, tech_tags에 하나라도 들어 있으면 찾고, 많이 들어 있는 공고를 앞에 둔다.
    - category, domain: 값이 같아야 한다.
    - 범위 조건: 양 끝 값을 포함한다.
    """
    conditions: list[ColumnElement] = [Document.duplicate_of.is_(None)]

    agency_similarity = project_name_similarity = keyword_matches = None
    if agency is not None and _compact(agency):
        agency_similarity = func.greatest(
            _name_similarity(agency, Document.agency), _name_similarity(agency, Document.project_name)
        )
    if project_name is not None and _compact(project_name):
        project_name_similarity = _name_similarity(project_name, Document.project_name)
    similarities = [value for value in (agency_similarity, project_name_similarity) if value is not None]
    if similarities:
        conditions.append(func.greatest(*similarities) >= min_name_similarity)

    words = [word for word in map(_compact, keywords) if word]
    if words:
        searched = _compact_column(
            func.concat_ws(
                " ",
                Document.project_name,
                func.array_to_string(Document.keywords, " "),
                func.array_to_string(Document.domain, " "),
                func.array_to_string(Document.tech_tags, " "),
            )
        )
        keyword_matches = reduce(add, [case((func.strpos(searched, word) > 0, 1), else_=0) for word in words])
        conditions.append(keyword_matches > 0)

    if category is not None:
        conditions.append(Document.category == category)
    if domain is not None:
        conditions.append(Document.domain.contains([domain]))

    # 범위 조건이나 정렬에 쓰는 값은 비어 있으면 비교할 수 없다. 그런 공고는 빼고 건수만 알려 준다.
    needed: list[ColumnElement] = []
    ranges: list[ColumnElement] = []
    for column, low, high, sorts in (
        (Document.budget_krw, budget_min, budget_max, ("budget_desc", "budget_asc")),
        (Document.duration_days, duration_days_min, duration_days_max, ()),
        (Document.bid_deadline_date, deadline_from, deadline_to, ("deadline_asc", "deadline_desc")),
    ):
        if low is not None:
            ranges.append(column >= low)
        if high is not None:
            ranges.append(column <= high)
        if low is not None or high is not None or sort in sorts:
            needed.append(column)

    matched = [*conditions, *(column.is_not(None) for column in needed), *ranges]
    total = await session.scalar(select(func.count()).select_from(Document).where(*matched))
    missing = 0
    if needed:
        without_value = or_(*(column.is_(None) for column in needed))
        missing = await session.scalar(select(func.count()).select_from(Document).where(*conditions, without_value))

    if sort == "budget_desc":
        order = [Document.budget_krw.desc()]
    elif sort == "budget_asc":
        order = [Document.budget_krw.asc()]
    elif sort == "deadline_asc":
        order = [Document.bid_deadline_date.asc(), Document.bid_deadline_time.asc().nulls_last()]
    elif sort == "deadline_desc":
        order = [Document.bid_deadline_date.desc(), Document.bid_deadline_time.desc().nulls_last()]
    else:
        order = []
        if similarities:
            order.append(reduce(add, similarities).desc())
        if keyword_matches is not None:
            order.append(keyword_matches.desc())

    query = (
        select(
            Document,
            (null() if agency_similarity is None else agency_similarity).cast(Float).label("agency_similarity"),
            (null() if project_name_similarity is None else project_name_similarity)
            .cast(Float)
            .label("project_name_similarity"),
            (null() if keyword_matches is None else keyword_matches).cast(Integer).label("keyword_matches"),
        )
        .where(*matched)
        .order_by(*order, Document.doc_id)
        .limit(limit)
    )
    rows = await session.execute(query)
    return DocumentSearchResult(
        matches=[DocumentMatch(*row) for row in rows], total=total or 0, missing=missing or 0
    )


async def replace_clients(session: AsyncSession, clients: list[dict]) -> None:
    """고객사 테이블 전체를 clients로 바꾼다. 하위 행에는 CSV와 맞춰 볼 고유한 값이 없어 고치지 않고 지운 뒤 다시 넣는다.

    clients의 key는 Client의 컬럼 이름과 relationship 이름(qualifications 등)이고, relationship의 값은 하위 행 목록이다.
    """
    # 하위 행은 외래 키의 ON DELETE CASCADE로 함께 지워진다.
    await session.execute(delete(Client))
    relationships = Client.__mapper__.relationships
    for client in clients:
        children = {
            name: [relationship.mapper.class_(**row) for row in client[name]]
            for name, relationship in relationships.items()
        }
        columns = {name: value for name, value in client.items() if name not in children}
        session.add(Client(**columns, **children))
    await session.flush()


async def get_clients(session: AsyncSession, client_ids: list[str] | None = None) -> list[Client]:
    """client_id 순서로 반환한다. 없는 client_id는 건너뛴다. client_ids를 주지 않으면 모든 고객사다.

    하위 행(qualifications, projects, staff)도 함께 읽는다.
    """
    query = select(Client).order_by(Client.client_id)
    if client_ids is not None:
        query = query.where(Client.client_id.in_(client_ids))
    return list(await session.scalars(query))


@dataclass(frozen=True)
class ClientMatch:
    client: Client
    # 0.0~1.0. name을 주지 않았으면 None이다.
    name_similarity: float | None
    # 조건에 맞은 하위 행의 id. key는 Client의 relationship 이름이고, 그 종류의 조건을 준 것만 들어 있다.
    matched: dict[str, set[int]]


@dataclass(frozen=True)
class ClientSearchResult:
    matches: list[ClientMatch]
    # 조건에 맞는 전체 건수. matches는 그중 limit건이다.
    total: int


def _months_before(day: date, months: int) -> date:
    """day에서 months개월 전의 같은 날. 그 달에 같은 날이 없으면 말일이다. date로 적을 수 없을 만큼 앞이면 date.min이다."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    if year < date.min.year:
        return date.min
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _contains(column: ColumnElement, word: str) -> ColumnElement:
    """띄어쓰기, 문장부호, 대소문자의 차이를 없애고 column에 word가 들어 있는지 본다."""
    return func.strpos(_compact_column(column), _compact(word)) > 0


async def search_clients(
    session: AsyncSession,
    *,
    min_name_similarity: float,
    as_of: date,
    name: str | None = None,
    company_size: str | None = None,
    region: str | None = None,
    is_large_group: bool | None = None,
    not_sanctioned: bool = False,
    qualification_type: str | None = None,
    qualification_codes: Sequence[str] = (),
    project_tags: Sequence[str] = (),
    project_min_amount_krw: int | None = None,
    project_completed_from: date | None = None,
    project_completed_to: date | None = None,
    exclude_subcontract: bool = False,
    staff_role: str | None = None,
    staff_min_grade: str | None = None,
    staff_min_tenure_months: int | None = None,
    staff_available_by: date | None = None,
    limit: int = 10,
) -> ClientSearchResult:
    """조건에 맞는 고객사를 찾는다. 준 조건은 모두 만족해야 한다. as_of는 제재, 자격의 유효기간, 재직 기간을 따지는 기준일이다.

    - name: 비슷한 이름. 비슷한 고객사를 앞에 둔다.
    - not_sanctioned: as_of에 부정당 제재 중이 아니다.
    - 자격: as_of에 유효한 자격만 본다(유효기간이 비어 있으면 제한이 없다고 본다). qualification_codes는 모두 가지고 있어야 한다.
    - 실적: 한 실적이 실적 조건을 모두 만족해야 한다. project_tags는 실적의 name, tags에 하나라도 들어 있으면 된다.
      값이 비어 있는 실적은 그 값의 조건(완료일, 하도급)에 맞지 않는 것으로 본다.
    - 인력: 한 사람이 인력 조건을 모두 만족해야 한다. staff_min_grade는 그 등급 이상이다.
      입사일이 비어 있으면 재직 기간 조건에 맞지 않고, 투입 가능일이 비어 있으면 언제든 투입할 수 있다고 본다.
    """
    conditions: list[ColumnElement] = []
    similarity = None
    if name is not None and _compact(name):
        similarity = _name_similarity(name, Client.name)
        conditions.append(similarity >= min_name_similarity)
    if company_size is not None:
        conditions.append(Client.company_size == company_size)
    if region is not None:
        conditions.append(Client.region == region)
    if is_large_group is not None:
        conditions.append(Client.is_large_group.is_(is_large_group))
    if not_sanctioned:
        conditions.append(or_(Client.sanctioned_until.is_(None), Client.sanctioned_until < as_of))

    # relationship 이름 → (하위 테이블, 조건에 맞는 행을 고르는 조건)
    children: dict[str, tuple[type, list[ColumnElement]]] = {}

    valid = [
        or_(ClientQualification.valid_from.is_(None), ClientQualification.valid_from <= as_of),
        or_(ClientQualification.valid_to.is_(None), ClientQualification.valid_to >= as_of),
    ]
    if qualification_type is not None:
        valid.append(ClientQualification.type == qualification_type)
    codes = [code.strip() for code in qualification_codes if code.strip()]
    for code in codes:
        owned = exists().where(ClientQualification.client_id == Client.client_id, *valid, ClientQualification.code == code)
        conditions.append(owned)
    if codes:
        children["qualifications"] = (ClientQualification, [*valid, ClientQualification.code.in_(codes)])
    elif qualification_type is not None:
        children["qualifications"] = (ClientQualification, valid)

    project: list[ColumnElement] = []
    words = [word for word in project_tags if _compact(word)]
    if words:
        searched = func.concat_ws(" ", ClientProject.name, func.array_to_string(ClientProject.tags, " "))
        project.append(or_(*(_contains(searched, word) for word in words)))
    if project_min_amount_krw is not None:
        project.append(ClientProject.amount_krw >= project_min_amount_krw)
    if project_completed_from is not None:
        project.append(ClientProject.completed_on >= project_completed_from)
    if project_completed_to is not None:
        project.append(ClientProject.completed_on <= project_completed_to)
    if exclude_subcontract:
        project.append(ClientProject.is_subcontract.is_(False))
    if project:
        children["projects"] = (ClientProject, project)

    staff: list[ColumnElement] = []
    if staff_role is not None and _compact(staff_role):
        staff.append(_contains(ClientStaff.role, staff_role))
    if staff_min_grade is not None:
        grades = get_args(Grade)
        staff.append(ClientStaff.grade.in_(grades[grades.index(staff_min_grade) :]))
    if staff_min_tenure_months is not None:
        staff.append(ClientStaff.joined_on <= _months_before(as_of, staff_min_tenure_months))
    if staff_available_by is not None:
        staff.append(or_(ClientStaff.available_from.is_(None), ClientStaff.available_from <= staff_available_by))
    if staff:
        children["staff"] = (ClientStaff, staff)

    for relationship, (model, child_conditions) in children.items():
        # 자격 코드는 위에서 코드마다 따로 확인했다.
        if relationship != "qualifications" or not codes:
            conditions.append(exists().where(model.client_id == Client.client_id, *child_conditions))

    total = await session.scalar(select(func.count()).select_from(Client).where(*conditions))
    order = [] if similarity is None else [similarity.desc()]
    query = (
        select(Client, (null() if similarity is None else similarity).cast(Float).label("name_similarity"))
        .where(*conditions)
        .order_by(*order, Client.client_id)
        .limit(limit)
    )
    found = (await session.execute(query)).all()
    client_ids = [client.client_id for client, _ in found]

    matched: dict[str, dict[str, set[int]]] = {client_id: {} for client_id in client_ids}
    for relationship, (model, child_conditions) in children.items():
        for client_id in client_ids:
            matched[client_id][relationship] = set()
        rows = await session.execute(
            select(model.client_id, model.id).where(model.client_id.in_(client_ids), *child_conditions)
        )
        for client_id, row_id in rows:
            matched[client_id][relationship].add(row_id)
    return ClientSearchResult(
        matches=[ClientMatch(client, score, matched[client.client_id]) for client, score in found], total=total or 0
    )
