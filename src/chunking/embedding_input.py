"""청크 파일을 임베딩 입력으로 바꾸는 함수와 특수기호 후처리 (API 호출 없음).

임베딩 호출과 벡터 저장은 이 파일의 범위가 아니다. 이 파일은 청크 JSONL을 읽어
(임베딩할 글, 함께 저장할 메타데이터) 쌍으로 만들어 주기만 한다.

사용 예:
    from embedding_input import read_chunks, to_records, batches
    records = to_records(read_chunks("structure_chunks.jsonl"))
    for batch in batches(records, 100):
        texts = [r["text"] for r in batch]        # 임베딩 모델에 넣을 글
        metas = [r["metadata"] for r in batch]    # 벡터와 함께 저장할 값

특수기호 후처리(run_pipeline.py 의 마지막 단계):
    python -X utf8 src/chunking/embedding_input.py <데이터 폴더>
structure_chunks.jsonl 을 읽어 embedding_text 를 더한 structure_chunks_cleaned.jsonl 을 만든다.
원문(text)과 나머지 칸은 바꾸지 않는다. 적용 규칙은 셋이다.
  1. 문장 중간 줄바꿈 -> 빈칸  (이어지는 표현으로 끝난 줄만)
  2. 같은 줄·칸 양끝에서 짝이 맞는 강조 별표 삭제
  3. 따로 떨어진 구분선(---, ===) 삭제
<br> 은 남긴다: 바꿔 보면 검색 점수가 오르지 않았다.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Iterator

# 벡터와 함께 저장할 항목 (임베딩에는 쓰지 않음)
META_KEYS = ("chunk_id", "doc_id", "org", "biz", "pages", "page_start", "page_end",
             "chunk_type", "heading_path", "req_codes", "parent_id", "part", "n_parts", "table_ids")


def _require_completed(path: Path) -> None:
    if (path.parent / ".in_progress").exists():
        raise ValueError("청크 생성이 끝나지 않았습니다. run_pipeline.py 를 다시 실행하세요.")


def _read_rows(path: Path, digest=None) -> list[dict]:
    out = []
    with path.open("rb") as stream:
        for no, raw in enumerate(stream, start=1):
            if digest is not None:
                digest.update(raw)
            line = raw.decode("utf-8-sig" if no == 1 else "utf-8")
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


def read_chunks(path) -> list[dict]:
    """청크 JSONL(한 줄이 청크 하나, UTF-8)을 읽어 dict 목록으로 돌려준다.

    생성 중이거나, JSON이 깨졌거나(ValueError), 객체가 아닌 줄(TypeError)이 있으면 예외를 낸다.
    """
    path = Path(path)
    _require_completed(path)
    rows = _read_rows(path)
    _require_completed(path)
    return rows


def read_structure(path) -> tuple[list[dict], str]:
    """청크 파일을 읽어 (청크 목록, 읽은 바로 그 바이트의 sha256)을 돌려준다.

    색인 이름에 이 해시가 들어가므로, 색인을 만들 때(src/pipelines/rag/build_index.py)와 열 때(서버, 평가) 같은 함수를 쓴다.
    읽는 동안 파일이 바뀌면 멈춘다.
    """
    path = Path(path)
    _require_completed(path)
    digest = hashlib.sha256()
    rows = _read_rows(path, digest)
    _require_completed(path)
    with path.open("rb") as stream:
        if digest.hexdigest() != hashlib.file_digest(stream, "sha256").hexdigest():
            raise ValueError("읽는 동안 청크 파일이 변경되었습니다.")
    _require_completed(path)
    return rows, digest.hexdigest()


def clean_text(text: str) -> str:
    """임베딩에 넣을 글만 정리한다 (청크 파일의 글과 원문 위치는 그대로).

    <br> 은 ↵(칸 안 줄바꿈 표시)로 바꾸고 칸 안의 겹친 공백만 줄인다. 같은 값의 칸은 지우지 않는다
    (병합 칸이 복제된 것인지 실제로 값이 같은 열인지 글만으로는 구별할 수 없다).
    """
    out = []
    for line in re.sub(r"<br\s*/?>", " ↵ ", text).split("\n"):
        if line.startswith("|") and line.endswith("|"):
            line = "| " + " | ".join(" ".join(c.split()) for c in line[1:-1].split("|")) + " |"
        out.append(line)
    return "\n".join(out)


def to_records(chunks: list[dict], skip_empty: bool = True, clean: bool = False, skip_toc: bool = False) -> list[dict]:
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
        if skip_toc and c.get("heading_path") == ["목차"]:
            continue
        out.append({"id": cid, "text": clean_text(text) if clean else text,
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


# ---------- 특수기호 후처리 ----------

# 한글 문장 내부의 명시적인 연결 표현에서만 줄을 잇는다.
CONTINUATION = re.compile(r"(?:[,，]|\s(?:및|또는|관련|대한|위한|따라|등의))\s*$")
STRUCTURAL_LINE = re.compile(
    r"^\s*(?:[|#>*◦○●□■※▶·\-–—]|[0-9]+[.)]|[가-힣][.)]|"
    r"제\s*[0-9]+\s*(?:장|절|조|항|호)|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.\s]|"
    r"(?:IV|V?I{1,3}|VI{1,3}|IX|X)[.\s]|\[|[`~]{3})"
)
EMPHASIS = re.compile(
    r"(^|\||<br>)([ \t]*)(\*{1,2})([가-힣][^*|<\n]{0,100}[가-힣0-9])\3"
    r"(?=[ \t]*(?:\||<br>|$))", re.MULTILINE,
)
LAYOUT_LINE = re.compile(r"^[ \t]*(?:-{8,}|={8,})[ \t]*$", re.MULTILINE)
CODE_FENCE = re.compile(r"^[ \t]*[`~]{3}", re.MULTILINE)


def soft_wraps(text: str) -> str:
    lines = text.split("\n")
    out = [lines[0]]
    for previous, line in zip(lines, lines[1:]):
        join = (
            bool(re.match(r"^[가-힣]", line))
            and not STRUCTURAL_LINE.match(previous)
            and not STRUCTURAL_LINE.match(line)
            and not re.search(r"[|`]", previous + line)
            and CONTINUATION.search(previous)
        )
        out.extend((" " if join else "\n", line))
    return "".join(out)


def tidy_text(text: str) -> str:
    """특수기호 후처리: 맨 앞 출처 머리말은 두고 본문에만 규칙을 적용한다."""
    header, separate, body = text.partition("\n")
    if not (separate and header.startswith("[") and header.endswith("]")):
        body, header, separate = text, "", ""
    if CODE_FENCE.search(body):
        return text
    body = EMPHASIS.sub(r"\1\2\4", body)
    body = LAYOUT_LINE.sub("", body)
    return header + separate + soft_wraps(body)


def write_cleaned(root) -> None:
    """<root>/data/processed 의 구조 청크에 embedding_text 를 더해 새 파일로 쓴다."""
    out = Path(root) / "data" / "processed"
    rows = [json.loads(x) for x in open(out / "structure_chunks.jsonl", encoding="utf-8")]
    changed, lines = 0, []
    for row in rows:
        new = tidy_text(row["text"])
        if not new.strip() or new.partition("\n")[0] != row["text"].partition("\n")[0]:
            sys.exit(f"머리말 또는 본문이 깨짐: {row['chunk_id']}")
        if new.count("|") != row["text"].count("|"):
            sys.exit(f"표의 칸 경계가 바뀜: {row['chunk_id']}")
        changed += new != row["text"]
        lines.append(json.dumps({**row, "embedding_text": new}, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")) + "\n")
    tmp = out / "structure_chunks_cleaned.jsonl.tmp"
    tmp.write_bytes("".join(lines).encode("utf-8"))
    os.replace(tmp, out / "structure_chunks_cleaned.jsonl")
    print(f"후처리: 청크 {len(rows):,} · 바뀐 청크 {changed:,}")


if __name__ == "__main__":
    write_cleaned(sys.argv[1])
