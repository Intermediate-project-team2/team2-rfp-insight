from collections.abc import Sequence, Set


def document_hit_at_k(
    retrieved_doc_ids: Sequence[str],
    relevant_doc_ids: Set[str],
    k: int,
) -> int:
    """최초 등장 순으로 중복을 제거하고 상위 K개 문서에서 정답을 찾는다."""
    if type(k) is not int or k < 1:
        raise ValueError("k는 양의 정수여야 합니다.")
    if not relevant_doc_ids:
        raise ValueError("정답 문서가 없습니다.")
    unique_docs = list(dict.fromkeys(retrieved_doc_ids))
    return int(any(doc_id in relevant_doc_ids for doc_id in unique_docs[:k]))
