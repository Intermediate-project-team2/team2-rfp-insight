import json
from pathlib import Path
from langchain_core.documents import Document


def read_data(path):
    """JSON 및 JSONL 파일을 읽는 함수"""

    path = Path(path)

    with open(path, "r", encoding="utf-8-sig") as f:

        # JSON 파일
        if path.suffix.lower() == ".json":

            data = json.load(f)

            # 문서 여러 개
            if isinstance(data, list):
                return data

            # 문서 한 개
            if isinstance(data, dict):
                return [data]

            raise ValueError("잘못된 JSON 데이터 형식입니다.")

        # JSONL 파일
        elif path.suffix.lower() == ".jsonl":

            return [
                json.loads(line)
                for line in f
                if line.strip()
            ]

        else:
            raise ValueError("JSON 또는 JSONL 파일만 지원합니다.")





def load_documents(path):
    """1. 페이지마다 Document 하나를 만들고 출처를 metadata에 남긴다."""
    docs = []
    seen = set()
    for row in read_data(path):
        meta = {key: row[key] for key in ("doc_id", "agency", "title")}
        if not all(isinstance(v, str) and v.strip() for v in meta.values()):
            raise ValueError(f"메타데이터를 확인하세요. {meta}")
        if meta["doc_id"] in seen:
            raise ValueError(f"중복 문서 ID {meta['doc_id']}")
        seen.add(meta["doc_id"])
        pages = set()
        for page in row["pages"]:
            number = page["page"]
            if type(number) is not int or number < 1 or number in pages:
                raise ValueError(f"페이지 번호 오류 {meta['doc_id']} p.{number}")
            pages.add(number)
            if page["text"].strip():
                docs.append(Document(page_content=page["text"],
                                     metadata={**meta, "page": number}))
    if not docs:
        raise ValueError("색인할 본문이 없습니다.")
    return docs
