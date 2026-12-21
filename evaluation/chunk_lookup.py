"""색인에 사용한 JSONL의 버전과 청크 ID를 검증하고 검색 결과에 원본 출처를 연결한다.

한 번 만든 조회표를 모든 질문에서 재사용한다. 연결 오류는 검색 실패로 채점하지 않는다.
"""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, Field, NonNegativeInt, PositiveInt

from src.retrieval.contract import RetrievedChunk
from src.vectorstore.documents import document_aliases, structure_body

Span = tuple[str, PositiveInt, NonNegativeInt, PositiveInt]


class SourceChunk(BaseModel):
    """원본에서 검색 평가에 필요한 필드만 보존한다."""

    chunk_id: str = Field(pattern=r"\S")
    doc_id: str = Field(pattern=r"\S")
    method: str
    text: str = Field(pattern=r"\S")
    pages: list[PositiveInt] = Field(min_length=1)
    spans: list[Span] = Field(min_length=1)
    also_pages: list[PositiveInt] = Field(default_factory=list)
    also_spans: list[Span] = Field(default_factory=list)
    duplicate_doc_ids: list[str] = Field(default_factory=list)

    @property
    def body(self) -> str:
        if self.method == "structure_v2":
            return structure_body(self.text)
        return self.text


class ChunkLookup:
    def __init__(self, chunks: Iterable[dict]):
        self._chunks: dict[str, SourceChunk] = {}
        for line, row in enumerate(chunks, 1):
            try:
                chunk = SourceChunk.model_validate(row)
                if chunk.chunk_id in self._chunks:
                    raise ValueError(f"중복 청크 ID {chunk.chunk_id}")
                if not chunk.body.strip():
                    raise ValueError("청크 본문 누락")
                for pages, spans in ((chunk.pages, chunk.spans),
                                     (chunk.also_pages, chunk.also_spans)):
                    if set(pages) != {p for _, p, _, _ in spans}:
                        raise ValueError("페이지와 span 불일치")
                    if any(start >= end for _, _, start, end in spans):
                        raise ValueError("잘못된 span 범위")
                self._chunks[chunk.chunk_id] = chunk
            except ValueError as exc:
                raise ValueError(f"청크 {line}행 오류: {exc}") from exc
        if not self._chunks:
            raise ValueError("청크 파일이 비어 있습니다.")

        self._aliases = document_aliases(
            (c.doc_id, c.duplicate_doc_ids) for c in self._chunks.values()
        )

    @property
    def aliases(self) -> dict[str, str]:
        return self._aliases.copy()

    @classmethod
    def from_jsonl(cls, path: Path, expected_sha256: str) -> "ChunkLookup":
        """컬렉션에 기록된 전체 SHA-256과 대조한 파일에서 조회표를 만든다."""
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected_sha256:
                raise ValueError("청크 파일과 컬렉션의 SHA-256 불일치")
            stream.seek(0)
            return cls(json.loads(line) for line in stream)

    def canonical(self, doc_id: str) -> str:
        return self._aliases.get(doc_id, doc_id)

    def resolve(self, hit: RetrievedChunk) -> SourceChunk:
        chunk = self._chunks.get(hit.chunk_id)
        if chunk is None:
            raise ValueError(f"원본에 없는 청크 ID {hit.chunk_id}")
        if chunk.doc_id != self.canonical(hit.doc_id):
            raise ValueError(f"검색 결과의 문서 ID 불일치 {hit.chunk_id}")
        return chunk
