"""doc_id -> 원본 PDF 경로. 파일 이름의 공백·전각 문자 차이를 없애고 맞춘다."""
import os
import re
import unicodedata
from pathlib import Path


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", os.path.splitext(s)[0])
    return re.sub(r"\s+", "", s)


def index(pdf_dir: Path, docs: dict) -> dict:
    """docs: doc_id -> 'doc' 이름. 같은 이름이 안 맞으면 앞부분이 긴 쪽으로 맞춘다."""
    files = {norm(f): pdf_dir / f for f in os.listdir(pdf_dir) if f.lower().endswith(".pdf")}
    out = {}
    for did, name in docs.items():
        n = norm(name)
        if n in files:
            out[did] = files[n]
            continue
        cand = [k for k in files if k.startswith(n[:25]) or n.startswith(k[:25])]
        if len(cand) == 1:
            out[did] = files[cand[0]]
    return out
