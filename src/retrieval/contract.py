"""에이전트 도구와 검색 구현이 함께 지키는 검색 함수의 입출력 형식."""

from typing import Protocol, Self

from pydantic import BaseModel, Field, model_validator


class RetrievedChunk(BaseModel):
    """검색된 chunk 하나. 사업명과 기관명은 넣지 않고 doc_id로 찾는다."""

    chunk_id: str
    doc_id: str = Field(description="공고 식별자. 예: R023")
    text: str
    page_start: int = Field(ge=1, description="PDF page 번호. 1부터 시작")
    page_end: int
    score: float = Field(description="클수록 질문과 관련 있음")

    @model_validator(mode="after")
    def check_page_order(self) -> Self:
        if self.page_start > self.page_end:
            raise ValueError("page_start는 page_end보다 클 수 없습니다.")
        return self


class Retriever(Protocol):
    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        """관련 있는 chunk를 score가 큰 순서로 최대 top_k개 반환한다.

        doc_ids가 None이면 전체 공고에서, 목록이면 그 공고에서만 찾는다.
        결과가 없으면 빈 리스트를 반환한다.
        """
        ...
