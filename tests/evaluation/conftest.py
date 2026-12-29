"""임시 구조 청크와 V1 라벨로 비공개 자료 없이 검색부터 집계까지 검증한다."""

import hashlib
import json
import sys

import pytest

from src import config


@pytest.fixture
def v1_dir():
    return config.PROJECT_ROOT / "data/evaluation/v1"


@pytest.fixture
def structure_path(tmp_path, monkeypatch, v1_dir):
    # 같은 질문에 서로 다른 정답 문서 두 개를 두고 기관 필터 효과를 검증한다.
    chunks = []
    for doc, org, text in [("A", "가시청", "사업 예산 100원"), ("B", "나시청", "사업 예산 200원")]:
        chunks.append(dict(chunk_id=f"{doc}#0000", doc_id=doc, org=org, biz="사업",
                           method="structure_v2", text=f"[{org}]\n{text}", pages=[1],
                           page_start=1, page_end=1, spans=[["", 1, 0, len(text)]]))
    path = tmp_path / "inputs/processed/chunks/test-v1/structure_chunks.jsonl"
    path.parent.mkdir(parents=True)
    labels_dir = tmp_path / "inputs/evaluation/v1"
    labels_dir.mkdir(parents=True)
    path.write_text("\n".join(map(json.dumps, chunks)), encoding="utf-8")

    questions = json.loads((v1_dir / "v1_questions_50.json").read_bytes())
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
    (labels_dir / "v1_questions_50.json").write_bytes(raw)
    (labels_dir / "v1_questions_50.sha256").write_text(hashlib.sha256(raw).hexdigest())
    (labels_dir / "v1_retrieval_labels.json").write_text(json.dumps(labels))
    # 개인 설정과 분리된 프로젝트 루트에서 상대 경로 해석까지 검증한다.
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    config_path = tmp_path / "configs/experiment.toml"
    config_path.parent.mkdir()
    config_path.write_text(
        '[retrieval]\ntop_k = 9\nmetadata_similarity_threshold = 0.8\n'
        '[embedding]\nprovider = "openai"\nmodel = "test-model"\n'
        '[chunking]\nmethod = "structure_v2"\npath = "processed/chunks/test-v1/structure_chunks.jsonl"\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
        '[llm]\nprovider = "openai"\nmodel = "test-model"\ntimeout_seconds = 1\nmax_retries = 0\n'
        '[document_search]\nmin_name_similarity = 0.6\n'
    )
    monkeypatch.setenv("RFP_CONFIG_FILE", "configs/experiment.toml")
    monkeypatch.setenv("RFP_DATA_DIR", "inputs")
    return path


@pytest.fixture
def indexed(structure_path, tmp_path, monkeypatch):
    import chromadb
    from src.pipelines.rag import build_index

    monkeypatch.setattr(build_index.chroma, "create_client",
                        lambda *_: chromadb.PersistentClient(path=str(tmp_path / "chroma")))
    monkeypatch.setattr(sys, "argv", ["build_index"])
    build_index.main()
    return structure_path


@pytest.fixture
def parent_child(structure_path):
    """structure_path의 청크를 parent로 옮기고 그 자리에는 child를 둔 뒤 설정에 [parent_child]를 넣는다. parent 파일을 돌려준다.

    색인도 필요하면 indexed보다 먼저 적는다. parent에는 child에 없는 사업 기간이 있다.
    child의 method는 parent와 다르다. 설정의 [chunking] method는 child의 것이다.
    """
    children, parents = [], []
    for number, row in enumerate(map(json.loads, structure_path.read_text(encoding="utf-8").splitlines()), 1):
        header, body = row["text"].split("\n")
        period = f"사업 기간 {number}년"
        parents.append(dict(row, text=f"{header}\n{body}\n\n{period}",
                            spans=[*row["spans"], ["\n\n", 1, 50, 50 + len(period)]]))
        children.append(dict(row, chunk_id=f"{row['chunk_id']}:c0001", parent_chunk_id=row["chunk_id"], method="child_v1"))
    parent_path = structure_path.parents[1] / "test-parent-v1/structure_chunks.jsonl"
    parent_path.parent.mkdir()
    parent_path.write_text("\n".join(map(json.dumps, parents)), encoding="utf-8")
    structure_path.write_text("\n".join(map(json.dumps, children)), encoding="utf-8")
    config_path = config.PROJECT_ROOT / "configs/experiment.toml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace('method = "structure_v2"', 'method = "child_v1"')
        + '[parent_child]\nparent_path = "processed/chunks/test-parent-v1/structure_chunks.jsonl"\ncandidate_k = 20\n',
        encoding="utf-8")
    return parent_path
