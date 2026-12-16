from langchain_text_splitters import RecursiveCharacterTextSplitter
from src.pipelines.rfp_settings import CHUNK_SIZE, CHUNK_OVERLAP

def split_documents(docs, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """페이지 안에서 문단, 줄, 공백 순으로 경계를 찾는다"""
    if not 0 <= overlap < size:
        raise ValueError("0 <= overlap < size 조건을 확인하세요.")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", " ", ""], add_start_index=True
    )
    return splitter.split_documents(docs)