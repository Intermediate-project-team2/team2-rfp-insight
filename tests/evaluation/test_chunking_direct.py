import asyncio
import json
from types import SimpleNamespace

from evaluation.chunking.direct import questions, retrieve, restore
from evaluation.retrieval.experiment import load_structure, digest
from src.retrieval.contract import RetrievedChunk
from src.chunking.experiment import save


def test_service_only(structure_path, tmp_path, monkeypatch):
    import tiktoken
    monkeypatch.setattr(tiktoken, "get_encoding", lambda _: SimpleNamespace(encode_ordinary=list))
    chunks, lookup = load_structure(structure_path, digest(structure_path), "structure_v2")
    docs = {d.metadata["doc_id"]: d.metadata for d in chunks}
    cases, cohort = questions(structure_path.parents[1] / "evaluation/v1", lookup, docs)

    class FakeRetriever:
        async def retrieve(self, query, doc_ids=None, top_k=4):
            return [RetrievedChunk(chunk_id=d+"#0000", doc_id=d, page_start=1, page_end=1,
                                   text="사업 예산 100원", score=1) for d in doc_ids or docs]

    save(tmp_path / "manifest.json", {"id": "E0"})
    save(tmp_path / "quality.json", dict(index_tokens=33, estimated_usd=None))
    spec = SimpleNamespace(name="collection", chunk_count=2)
    metrics = asyncio.run(retrieve(tmp_path, cases, cohort, lookup, docs, FakeRetriever(), .75, spec))
    assert metrics["complete"] and metrics["questions"] == 2
    assert metrics["evidence_mrr"] == .75
    rows = [json.loads(line) for line in (tmp_path / "retrieval/records.jsonl").read_text().splitlines()]
    assert [r["scenario"] for r in rows] == ["full", "full"]
    assert restore(rows[0], lookup)[1].text == "사업 예산 200원"

    # 두 질문의 문자열이 동일해도 qid로 복원하고 생성 시 다시 검색하지 않는다.
    from evaluation.chunking.direct import generate
    from evaluation.generation import baseline, __main__ as cli
    from src import config
    from src.llm import client
    settings = config.load_settings()
    monkeypatch.setattr(baseline, "get_code_version", lambda: {})
    monkeypatch.setattr(client, "create_llm", lambda *a, **kw: SimpleNamespace(
        invoke=lambda messages: SimpleNamespace(text="답변", usage_metadata={})))
    spec.provider, spec.model, spec.source_sha256 = "test", "demo", digest(structure_path)
    folder = settings.data_dir / "runs/11-chunk-e0"
    folder.mkdir(parents=True)
    for file in ("retrieval", "metrics.json"):
        (tmp_path / file).rename(folder / file)
    generate(folder, settings, cases, cohort, lookup, docs, spec)
    answers = [json.loads(line) for line in (folder / "generation/answers.jsonl").read_text().splitlines()]
    assert [r["qid"] for r in answers] == cohort["qids"]
    assert all(r["answer"] == "답변" and len(r["contexts"]) == 2 for r in answers)
    assert list(cli._load_run(folder.name).questions) == cohort["qids"]
