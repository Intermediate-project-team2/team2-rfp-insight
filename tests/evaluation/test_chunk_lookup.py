"""청크 파일 버전, ID 일관성 및 중복 문서의 대표 ID 연결을 검증한다."""

import hashlib
import json

import pytest

from evaluation.retrieval.chunk_lookup import ChunkLookup
from src.retrieval.contract import RetrievedChunk


ROW = dict(chunk_id="R006#0000", doc_id="R006", duplicate_doc_ids=["R075"],
           method="structure_v2", text="[제목]\n예산", pages=[1], spans=[["", 1, 0, 2]])
HIT = RetrievedChunk(chunk_id=ROW["chunk_id"], doc_id="R075", text="예산",
                     page_start=1, page_end=1, score=0.5)


def test_load_once(tmp_path):
    path = tmp_path / "chunks.jsonl"
    path.write_text(json.dumps(ROW) + "\n")
    lookup = ChunkLookup.from_jsonl(path, hashlib.sha256(path.read_bytes()).hexdigest())
    assert lookup.resolve(HIT).body == "예산"
    assert lookup.canonical("R075") == "R006"
    with pytest.raises(ValueError, match="SHA-256"):
        ChunkLookup.from_jsonl(path, "wrong")


@pytest.mark.parametrize("rows", [
    [], [ROW, ROW],
    [ROW, dict(ROW, chunk_id="other", doc_id="R017")],
    [dict(ROW, pages=[2])],
    [dict(ROW, spans=[["", 1, 2, 1]])],
    [dict(ROW, text="[머리말만]")],
])
def test_bad_index(rows):
    with pytest.raises(ValueError):
        ChunkLookup(rows)


@pytest.mark.parametrize("change", [{"doc_id": "R099"}, {"chunk_id": "unknown"}])
def test_wrong_result(change):
    with pytest.raises(ValueError):
        ChunkLookup([ROW]).resolve(HIT.model_copy(update=change))
