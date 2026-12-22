"""질문셋마다 색인하고 검색할 문서 범위. 색인과 평가가 같은 청크 파일을 쓰도록 여기서만 정한다.

V0는 질문을 만들 때 쓴 문서 10건만, V1은 전체 문서를 쓴다. 서버의 색인은 이 범위와 관계없이 전체 문서다.
V0용 파일은 전체 청크 파일에서 10건의 줄만 그대로 옮긴 것이다. 색인 이름에 청크 파일의 해시가 들어가므로
전체 문서의 색인과 섞이지 않는다.

실행: V0용 청크 파일을 만들고 색인한다(유료 임베딩은 --configs-provider를 붙인다).
    python -m evaluation.corpus
    python -m src.pipelines.rag.build_index --structure data/processed/structure_chunks_v0.jsonl
"""

import json
import os
from pathlib import Path

from src.config import load_settings

FULL_FILE = "processed/structure_chunks.jsonl"
V0_FILE = "processed/structure_chunks_v0.jsonl"
# data/evaluation/v0/README.md에 적힌 V0 대표 문서 10건
V0_DOC_IDS = frozenset({"R001", "R008", "R013", "R018", "R026", "R036", "R064", "R068", "R087", "R092"})


def chunk_file(data_dir: Path, question_set: str) -> Path:
    """질문셋을 평가할 때 쓰는 청크 파일. V0용 파일이 없거나 전체 파일과 내용이 다르면 다시 만든다.

    전체 청크 파일이 없으면 그 경로를 그대로 돌려준다. 파일이 없다는 안내는 부른 쪽이 한다.
    """
    full = data_dir / FULL_FILE
    if question_set != "V0" or not full.is_file():
        return full

    lines = [line for line in full.read_text(encoding="utf-8-sig").split("\n")
             if line.strip() and json.loads(line)["doc_id"] in V0_DOC_IDS]
    if not lines:
        raise ValueError(f"{full.name}에 V0 문서의 청크가 없습니다.")
    content = "".join(line + "\n" for line in lines).encode("utf-8")
    path = data_dir / V0_FILE
    if not path.is_file() or path.read_bytes() != content:
        # 쓰는 도중에 다른 명령이 반쯤 쓴 파일을 읽지 않도록 다 쓴 뒤에 이름을 바꾼다
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(content)
        temporary.replace(path)
    return path


if __name__ == "__main__":
    print(chunk_file(load_settings().data_dir, "V0"))
