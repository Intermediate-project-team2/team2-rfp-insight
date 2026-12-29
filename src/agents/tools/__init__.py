"""에이전트가 쓰는 도구. 설정값(top_k, min_name_similarity)은 LLM이 고르지 않고 여기서 넣는다.

min_name_similarity는 공고의 기관명·사업명과 고객사 이름을 찾을 때 함께 쓴다.
"""

from collections.abc import Callable
from datetime import date

from langchain_core.tools import BaseTool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.nodes import kst_today
from src.agents.tools.calculate import calculate, days_between
from src.agents.tools.clients import build_client_tools
from src.agents.tools.notices import build_notice_tools
from src.agents.tools.retrieve import build_retrieve_tool
from src.retrieval.contract import Retriever


def build_tools(
    session_factory: async_sessionmaker[AsyncSession],
    retriever: Retriever,
    *,
    top_k: int,
    min_name_similarity: float,
    today: Callable[[], date] = kst_today,
) -> list[BaseTool]:
    """today는 고객사 도구가 기준일을 비웠을 때 쓰는 오늘 날짜다. 평가에서 질문한 날로 고정할 때만 바꾼다."""
    return [
        *build_notice_tools(session_factory, min_name_similarity),
        build_retrieve_tool(retriever, session_factory, top_k),
        *build_client_tools(session_factory, min_name_similarity, today),
        calculate,
        days_between,
    ]
