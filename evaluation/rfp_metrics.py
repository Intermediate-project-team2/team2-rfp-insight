from src.utils.rfp_documents import read_data
from src.retrieval.rfp_search import get_retriever


def evaluate(store, path, k, filtered):
    cases = read_data(path)
    if not cases:
        raise ValueError("평가 데이터가 비어 있습니다.")
    ranks = []
    for case in cases:
        filters = case.get("filters", {}) if filtered else {}
        results = get_retriever(store, k, **filters).invoke(case["question"])
        rank = 0
        for i, doc in enumerate(results, 1):
            if (doc.metadata["doc_id"] == case["doc_id"]
                    and doc.metadata["page"] == case["page"]
                    and case["evidence"] in doc.page_content):
                rank = i
                break
        ranks.append(rank)
    hit = sum(bool(r) for r in ranks) / len(cases)
    mrr = sum(1/r for r in ranks if r) / len(cases)
    print(f"순위 {ranks} | Hit@{k} {hit:.3f} | MRR@{k} {mrr:.3f}")
