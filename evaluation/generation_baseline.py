
import json
from pathlib import Path

from langchain_core.documents import Document
from src.utils.rfp_documents import read_data
from src.vectorstore.memory import build_store
from src.retrieval.rfp_search import get_retriever
from src.pipelines.rfp_settings import TOP_K


# 프로젝트 루트 경로
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# 평가 질문 세트 경로
QUESTION_SET_PATH = (
    PROJECT_ROOT / "data" / "evaluation" / "v1"
    / "v1_questions_50.json"
)

# 청킹 완료 데이터 경로
CHUNK_DATA_PATH = (
    PROJECT_ROOT / "data" / "processed"
    / "structure_chunks_최종_14563_64600eca.jsonl"
)


def load_questions(path: Path = QUESTION_SET_PATH) -> list[dict]:
    """평가 질문 세트 JSON 파일을 불러온다."""

    with path.open("r", encoding="utf-8") as file:
        questions = json.load(file)

    return questions


def load_chunks(path: Path) -> list[Document]:
    """청킹 완료 데이터를 LangChain Document 객체로 변환한다."""

    rows = read_data(path)
    chunks = []

    for row in rows:
        chunk = Document(
            page_content=row["text"],
            metadata={
                "chunk_id": row["chunk_id"],
                "doc_id": row["doc_id"],
                "agency": row["org"],
                "title": row["biz"],
                "page": row["page_start"],
                "page_start": row["page_start"],
                "page_end": row["page_end"],
                "chunk_type": row["chunk_type"],
            },
        )

        chunks.append(chunk)

    return chunks


def create_retriever(data_path: Path, top_k: int = TOP_K):
    """청킹 완료 데이터를 기반으로 검색 객체를 생성한다."""

    # 1. 청킹 완료 데이터 불러오기
    chunks = load_chunks(data_path)

    # 2. 임베딩 및 Vector Store 구성
    store = build_store(chunks)

    # 3. Top-K 검색 객체 생성
    retriever = get_retriever(store, k=top_k)

    return retriever


def retrieve_chunks(retriever, question: str):
    """평가 질문을 기반으로 관련 청크를 검색한다."""

    results = retriever.invoke(question)

    return results


if __name__ == "__main__":

    # 평가 질문 세트 로드 확인
    questions = load_questions()

    print(f"전체 질문 수: {len(questions)}")
    print("첫 번째 질문 ID:", questions[0]["qid"])
    print("첫 번째 질문:", questions[0]["question"])

    # 청킹 데이터 로드 확인
    chunks = load_chunks(CHUNK_DATA_PATH)

    print(f"\n전체 청크 수: {len(chunks)}")
    print("첫 번째 청크 메타데이터:", chunks[0].metadata)
    print("첫 번째 청크 본문:", chunks[0].page_content[:200])
