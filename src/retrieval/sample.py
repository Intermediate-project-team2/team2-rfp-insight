"""실제 검색이 완성되기 전에 쓰는 샘플 검색. 공고는 모두 가상이다."""

import json
from pathlib import Path

from src.retrieval.contract import RetrievedChunk

SAMPLE_CHUNKS = Path(__file__).with_name("sample_chunks.jsonl")


class SampleRetriever:
    """질문의 단어가 본문에 들어 있는 비율을 score로 쓴다."""

    def __init__(self) -> None:
        with SAMPLE_CHUNKS.open(encoding="utf-8") as file:
            self._rows = [json.loads(line) for line in file]

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        words = query.split()
        chunks = []
        for row in self._rows:
            if doc_ids is not None and row["doc_id"] not in doc_ids:
                continue
            matched = sum(word in row["text"] for word in words)
            if matched:
                chunks.append(RetrievedChunk(**row, score=matched / len(words)))
        chunks.sort(key=lambda chunk: chunk.score, reverse=True)
        return chunks[:top_k]
