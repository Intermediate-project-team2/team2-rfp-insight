"""공고 본문을 검색하는 도구. 검색 구현은 src/retrieval/contract.py의 Retriever를 지키면 무엇이든 된다."""

import json

from langchain_core.tools import BaseTool, tool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.state import Source
from src.db import crud
from src.retrieval.contract import Retriever


def build_retrieve_tool(
    retriever: Retriever, session_factory: async_sessionmaker[AsyncSession], top_k: int
) -> BaseTool:
    """top_k는 설정값(configs/)이고 LLM이 고르는 인자가 아니다."""

    @tool(response_format="content_and_artifact", parse_docstring=True)
    async def retrieve_with_query_and_doc_ids(query: str, doc_ids: list[str] | None = None) -> tuple[str, list[Source]]:
        """공고 본문에서 질문과 관련 있는 부분(chunk)을 찾는다. metadata에 없는 내용은 모두 이 도구로 찾는다.

        요구사항, 평가 방식, 참가 자격, 과업 내용처럼 본문에 있는 내용과,
        metadata 값 중 문서 위치를 모르는 값(source_id가 null)의 근거를 찾을 때 쓴다.

        Args:
            query: 찾을 내용. 본문에 나올 법한 낱말로 쓴다. 예: "보안 요구사항"
            doc_ids: 검색할 공고의 식별자 목록. 어느 공고인지 알면 반드시 넣는다. 생략하면 전체 공고에서 찾는다.
        """
        # 점수가 낮아도 거르지 않고 그대로 돌려준다. 관련 없는 결과를 거르는 것은 grade(BACKLOG 6단계)다.
        chunks = await retriever.retrieve(query, doc_ids or None, top_k)
        async with session_factory() as session:
            documents = await crud.get_documents(session, sorted({chunk.doc_id for chunk in chunks}))
        titles = {document.doc_id: document.project_name for document in documents}

        described: list[dict] = []
        sources: list[Source] = []
        for chunk in chunks:
            title = titles.get(chunk.doc_id, chunk.doc_id)
            described.append(
                {
                    "source_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "project_name": title,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "text": chunk.text,
                }
            )
            sources.append(
                Source(
                    source_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    title=title,
                    page=chunk.page_start,
                    text=chunk.text,
                    quote_is_text=False,
                    spans=chunk.spans,
                )
            )
        content: dict = {"chunks": described}
        if not described:
            content["note"] = "검색 결과가 없습니다. 지어내지 말고, 다른 낱말로 다시 찾거나 문서에서 찾지 못했다고 답하세요."
        return json.dumps(content, ensure_ascii=False), sources

    return retrieve_with_query_and_doc_ids
