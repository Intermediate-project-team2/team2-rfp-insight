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
import hashlib
import json
from pathlib import Path
from typing import Iterator

# 벡터와 함께 저장할 항목 (임베딩에는 쓰지 않음)
META_KEYS = ("chunk_id", "doc_id", "org", "biz", "pages", "page_start", "page_end",
             "chunk_type", "heading_path", "req_codes", "parent_id", "part", "n_parts", "table_ids")


def read_chunks(path) -> list[dict]:
    """청크 JSONL(한 줄이 청크 하나, UTF-8)을 읽어 dict 목록으로 돌려준다.

    JSON이 깨졌거나(ValueError) 객체가 아닌 줄(TypeError)이 있으면 행 번호와 함께 예외를 낸다.
    """
    out = []
    with open(Path(path), encoding="utf-8-sig") as f:
        for no, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"JSONL {no}행: JSON 형식 오류") from e
            if not isinstance(row, dict):
                raise TypeError(f"JSONL {no}행: 객체(dict)가 필요함")
            out.append(row)
    return out


def read_structure(path) -> tuple[list[dict], str]:
    """청크 파일을 읽어 (청크 목록, 파일의 sha256)을 돌려준다.

    색인 이름에 이 해시가 들어가므로, 색인을 만들 때(src/pipelines/rag/build_index.py)와 열 때(서버, 평가) 같은 함수를 쓴다.
    읽는 동안 파일이 바뀌면 다른 내용의 해시가 붙지 않도록 멈춘다.
    """
    path = Path(path)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    rows = read_chunks(path)
    with path.open("rb") as stream:
        if digest != hashlib.file_digest(stream, "sha256").hexdigest():
            raise ValueError("읽는 동안 청크 파일이 변경되었습니다.")
    return rows, digest


def to_records(chunks: list[dict], skip_empty: bool = True) -> list[dict]:
    """청크마다 {"id", "text", "metadata"} 로 바꾼다.

    id        : chunk_id (벡터 저장소의 키로 쓴다. 비어 있지 않은 str, 중복 불가)
    text      : 청크의 text 그대로 (구조 기반은 맨 앞에 출처 꼬리표가 이미 붙어 있다)
    metadata  : META_KEYS 에 든 항목 (값이 없으면 None 또는 빈 목록)

    chunk_id·text 키가 없거나(KeyError), 타입이 틀렸거나(TypeError/ValueError), chunk_id가 겹치면(ValueError)
    조용히 넘어가지 않고 예외를 낸다. skip_empty=True면 공백뿐인 text만 건너뛴다.
    """
    if not isinstance(skip_empty, bool):
        raise TypeError("skip_empty는 bool이어야 함")
    out, seen = [], set()
    for i, c in enumerate(chunks):
        if not isinstance(c, dict):
            raise TypeError(f"청크 {i}: dict가 필요함")
        for k in ("chunk_id", "text"):
            if k not in c:
                raise KeyError(f"청크 {i}: {k} 없음")
        cid, text = c["chunk_id"], c["text"]
        if not isinstance(cid, str) or not cid.strip():
            raise ValueError(f"청크 {i}: chunk_id가 비어 있거나 str이 아님")
        if not isinstance(text, str):
            raise TypeError(f"청크 {i}: text는 str이어야 함")
        if cid in seen:
            raise ValueError(f"청크 {i}: chunk_id 중복 {cid}")
        seen.add(cid)
        if skip_empty and not text.strip():
            continue
        out.append({"id": cid, "text": text,
                    "metadata": {k: c.get(k) for k in META_KEYS}})
    return out


def batches(records: list[dict], size: int) -> Iterator[list[dict]]:
    """records 를 size 개씩 묶어 차례로 돌려준다 (임베딩 요청 단위로 쓴다).

    size는 1 이상의 int(bool 제외)여야 한다. 아니면 순회를 시작할 때 TypeError/ValueError.
    """
    if type(size) is not int:
        raise TypeError("size는 int여야 함")
    if size <= 0:
        raise ValueError("size는 1 이상이어야 함")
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
