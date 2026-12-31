"""질문셋마다 검색할 문서 범위. 검색 평가, 답변 생성, 에이전트 평가가 같은 범위를 쓰도록 여기서만 정한다.

V0는 질문을 만들 때 쓴 문서 10건에서만, 에이전트 질문셋 AG-V0는 공고 8건에서만, V1은 전체 문서에서 찾는다.
색인은 둘 다 전체 문서로 만든 것 하나를 쓴다. V0용으로 따로 임베딩하지 않고 검색할 때 문서 번호로 거른다.
"""

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from src.db.models import Document
from src.retrieval.contract import RetrievedChunk, Retriever
from src.retrieval.parent_reranker import RetrievalTrace

# data/evaluation/v0/README.md에 적힌 V0 대표 문서 10건
V0_DOC_IDS = ("R001", "R008", "R013", "R018", "R026", "R036", "R064", "R068", "R087", "R092")
# data/evaluation/agent/README.md에 적힌 AG-V0의 공고 8건. 고객사 테이블은 좁히지 않는다(가상 고객사 5곳이 전부다)
AGENT_V0_DOC_IDS = ("R010", "R017", "R018", "R025", "R045", "R046", "R052", "R100")


def search_doc_ids(question_set: str) -> list[str] | None:
    """검색할 문서 번호. None은 전체 문서다."""
    scope = {"V0": V0_DOC_IDS, "AG-V0": AGENT_V0_DOC_IDS}.get(question_set)
    return list(scope) if scope is not None else None


class ScopedRetriever:
    """질문셋의 문서 범위 안에서만 찾는다. doc_ids를 함께 주면 둘 다에 있는 문서에서 찾는다."""

    def __init__(self, retriever: Retriever, question_set: str):
        self._retriever = retriever
        self._scope = search_doc_ids(question_set)

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        return await self._retriever.retrieve(query, doc_ids=self._in_scope(doc_ids), top_k=top_k)

    async def retrieve_with_trace(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> tuple[list[RetrievedChunk], RetrievalTrace | None]:
        """retrieve와 같고, CE 검색기면 CE가 점수를 매긴 parent 전체(RetrievalTrace)도 함께 돌려준다.

        CE를 쓰지 않는 검색기에는 retrieve_with_trace가 없으므로 trace가 None이다. 평가 실행(agent_run)이 CE 후보를 기록할 때 쓴다.
        """
        with_trace = getattr(self._retriever, "retrieve_with_trace", None)
        if with_trace is None:
            return await self.retrieve(query, doc_ids, top_k), None
        return await with_trace(query, doc_ids=self._in_scope(doc_ids), top_k=top_k)

    def _in_scope(self, doc_ids: list[str] | None) -> list[str] | None:
        if self._scope is None:
            return doc_ids
        return self._scope if doc_ids is None else [d for d in doc_ids if d in self._scope]


def scoped_session_factory(
    session_factory: async_sessionmaker[AsyncSession], question_set: str
) -> async_sessionmaker[AsyncSession]:
    """documents 테이블을 읽을 때도 질문셋의 문서 범위만 보이게 한다. 에이전트의 metadata 도구에 쓴다.

    본문 검색만 좁히면 metadata 도구가 범위 밖 공고를 찾아 온다. 도구와 조회 코드는 고치지 않고 SELECT마다 조건을 더한다.
    """
    scope = search_doc_ids(question_set)
    if scope is None:
        return session_factory

    class ScopedSession(Session):
        pass

    @event.listens_for(ScopedSession, "do_orm_execute")
    def only_scope(state: ORMExecuteState) -> None:
        if state.is_select:
            state.statement = state.statement.options(with_loader_criteria(Document, Document.doc_id.in_(scope)))

    return async_sessionmaker(**session_factory.kw, sync_session_class=ScopedSession)
