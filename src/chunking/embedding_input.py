"""청크 파일을 임베딩 입력으로 바꾸는 함수 (API 호출 없음).

임베딩 호출과 벡터 저장은 이 파일의 범위가 아니다. 이 파일은 청크 JSONL을 읽어
(임베딩할 글, 함께 저장할 메타데이터) 쌍으로 만들어 주기만 한다.

사용 예:
    from embedding_input import read_chunks, to_records, batches
    records = to_records(read_chunks("structure_chunks.jsonl"))
    for batch in batches(records, 100):
        texts = [r["text"] for r in batch]        # 임베딩 모델에 넣을 글
        metas = [r["metadata"] for r in batch]    # 벡터와 함께 저장할 값
"""
import json
from pathlib import Path
from typing import Iterator

# 벡터와 함께 저장할 항목 (임베딩에는 쓰지 않음)
META_KEYS = ("chunk_id", "doc_id", "org", "biz", "pages", "page_start", "page_end",
             "chunk_type", "heading_path", "req_codes", "parent_id", "part", "n_parts", "table_ids")


def read_chunks(path) -> list[dict]:
    """청크 JSONL(한 줄이 청크 하나, UTF-8)을 읽어 dict 목록으로 돌려준다."""
    with open(Path(path), encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def to_records(chunks: list[dict], skip_empty: bool = True) -> list[dict]:
    """청크마다 {"id", "text", "metadata"} 로 바꾼다.

    id        : chunk_id (벡터 저장소의 키로 쓴다)
    text      : 청크의 text 그대로 (구조 기반은 맨 앞에 출처 꼬리표가 이미 붙어 있다)
    metadata  : META_KEYS 에 든 항목 (값이 없으면 None 또는 빈 목록)
    """
    out = []
    for c in chunks:
        text = c.get("text", "")
        if skip_empty and not text.strip():
            continue
        out.append({"id": c["chunk_id"], "text": text,
                    "metadata": {k: c.get(k) for k in META_KEYS}})
    return out


def batches(records: list[dict], size: int) -> Iterator[list[dict]]:
    """records 를 size 개씩 묶어 차례로 돌려준다 (임베딩 요청 단위로 쓴다)."""
    for i in range(0, len(records), size):
        yield records[i:i + size]


def parent_group(chunks: list[dict]) -> dict[str, list[dict]]:
    """parent_id 가 같은 조각끼리 묶는다 (나뉜 조각의 앞뒤를 함께 불러올 때)."""
    groups: dict[str, list[dict]] = {}
    for c in chunks:
        if c.get("parent_id"):
            groups.setdefault(c["parent_id"], []).append(c)
    for g in groups.values():
        g.sort(key=lambda x: x.get("part") or 0)
    return groups
