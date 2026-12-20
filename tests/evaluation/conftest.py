"""임시 구조 청크와 V1 라벨로 비공개 자료 없이 검색부터 집계까지 검증한다."""

import hashlib
import json

import pytest

from evaluation import experiment
from evaluation.dataset import V1


@pytest.fixture
def structure_path(tmp_path, monkeypatch):
    # 같은 질문에 서로 다른 정답 문서 두 개를 두고 기관 필터 효과를 검증한다.
    chunks = []
    for doc, org, text in [("A", "가시청", "사업 예산 100원"), ("B", "나시청", "사업 예산 200원")]:
        chunks.append(dict(chunk_id=f"{doc}#0000", doc_id=doc, org=org, biz="사업",
                           method="structure_v2", text=f"[{org}]\n{text}", pages=[1],
                           page_start=1, page_end=1, spans=[["", 1, 0, len(text)]]))
    path = tmp_path / "structure.jsonl"
    path.write_text("\n".join(map(json.dumps, chunks)), encoding="utf-8")

    questions = json.loads((V1 / "v1_questions_50.json").read_bytes())
    labels = []
    for q in questions:
        mode = {"multi_document": "multi_document", "follow_up": "conversational"}.get(
            q["category"], "standard")
        if q.get("expected_behavior") == "no_answer":
            mode = "no_answer"
        if q["qid"] == "V1-C-09":
            mode = "no_retrieval"
        label = dict(evaluation_mode=mode, relevant_doc_ids=[], evidence_groups=[],
                     filters={}, filter_source=None, standalone_question=None, retrieval_tags=[])
        if q["qid"] in ("V1-F-01", "V1-F-02"):
            chunk = chunks[int(q["qid"][-1]) - 1]
            doc = chunk["doc_id"]
            q.update(question="사업 예산 100원", evidence=[
                dict(doc_id=doc, page=1, quote=chunk["text"].splitlines()[1])])
            label.update(relevant_doc_ids=[doc], filters={"agency": chunk["org"]},
                         filter_source="user", evidence_groups=[
                             dict(group_id="G1", description="예산", evidence_indices=[0],
                                  match_type="all")])
        labels.append(dict(qid=q["qid"], retrieval=label))
    raw = json.dumps(questions).encode()
    (tmp_path / "v1_questions_50.json").write_bytes(raw)
    (tmp_path / "v1_questions_50.sha256").write_text(hashlib.sha256(raw).hexdigest())
    (tmp_path / "v1_retrieval_labels.json").write_text(json.dumps(labels))
    monkeypatch.setattr(experiment, "V1", tmp_path)
    monkeypatch.setattr(experiment, "STRUCTURE_PATH", path)
    return path
