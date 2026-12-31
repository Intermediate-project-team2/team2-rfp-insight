"""저장된 전체 Parent CE 점수로 모듈의 Top-4를 재현한다. 모델·Chroma·API를 부르지 않는다."""

import argparse
import asyncio
import hashlib
import json
from dataclasses import replace
from pathlib import Path

from src.chunking.embedding_input import read_structure
from src.config import RerankingConfig, load_config_file, load_settings
from src.retrieval.contract import RetrievedChunk
from src.retrieval.factory import read_parents
from src.retrieval.parent_reranker import PairScore, ParentRerankingRetriever, expand_parents
from src.vectorstore.documents import structure_body


def jsonlines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def replay(run: Path, data_dir: Path) -> dict:
    config = load_config_file(run / "setting.toml")
    settings = replace(load_settings(), data_dir=data_dir, config_file=run / "setting.toml",
                       chunking=config.chunking, parent_child=config.parent_child)
    if settings.parent_child is None or settings.parent_child.candidate_k != 40 or config.retrieval.top_k != 4:
        raise ValueError("이 재현 검사는 ce-parent-k40 / 최종 Parent K=4 전용입니다.")
    identity = json.loads((run / "run_identity.json").read_text(encoding="utf-8"))
    if identity.get("target") != "parent" or identity.get("k") != 40:
        raise ValueError("Parent K40 실행 기록이 아닙니다.")
    expected = RerankingConfig()
    model = identity.get("reranker") or {}
    if (model.get("model") != expected.model or model.get("revision") != expected.revision
            or model.get("dtype") != "torch.float16" or model.get("max_length") != 8192
            or model.get("batch_size") != 2 or identity.get("final_k") != 4
            or identity["provenance"].get("input_policy") != "body-only-v2"):
        raise ValueError("원래 BGE Parent K40 FP16 본문 전용 조건과 다릅니다.")
    for path, key in [(settings.chunk_file, "child_sha256"), (settings.parent_chunk_file, "parent_sha256")]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != identity["provenance"][key]:
            raise ValueError("원래 실험과 청크 파일 해시가 다릅니다.")
    child_rows, _ = read_structure(settings.chunk_file)
    by_id = {r["chunk_id"]: r for r in child_rows}
    parent_of = read_parents(settings, child_rows)
    counts = {}
    for version in ("v0", "v1"):
        directory = run / "retrieval" / version
        records = jsonlines(directory / "records.jsonl")
        logs = {r["qid"]: r for r in jsonlines(directory / "rankings.jsonl")}
        if len(records) != 30 or len({r["qid"] for r in records}) != 30 or set(logs) != {r["qid"] for r in records}:
            raise ValueError("각 버전에 서로 다른 30문항의 결과와 전체 순위가 필요합니다.")
        matched = 0
        for record in records:
            children = []
            for hit in sorted(record["child_hits"], key=lambda h: h["rank"]):
                row = by_id[hit["chunk_id"]]
                children.append(RetrievedChunk(
                    chunk_id=row["chunk_id"], doc_id=row["doc_id"], text=structure_body(row["text"]),
                    page_start=row["page_start"], page_end=row["page_end"], score=hit["score"],
                ))
            candidates = expand_parents(children, parent_of)
            saved = {r["candidate_id"]: r for r in logs[record["qid"]]["scored_candidates"]}
            if set(saved) != {c.chunk.chunk_id for c in candidates}:
                raise ValueError("전체 Parent 점수 캐시가 누락되었습니다.")
            if any(saved[c.chunk.chunk_id]["original_rank"] != c.dense_rank for c in candidates):
                raise ValueError("원래 dense Parent 순위가 다릅니다.")

            class CachedChildren:
                async def retrieve(self, query, doc_ids=None, top_k=4):
                    assert top_k == 40
                    return children

            class CachedScorer:
                async def score(self, query, texts):
                    assert list(texts) == [c.chunk.text for c in candidates]
                    return [PairScore(saved[c.chunk.chunk_id]["rerank_score"],
                                      saved[c.chunk.chunk_id]["details"]["original_tokens"],
                                      saved[c.chunk.chunk_id]["details"]["input_tokens"]) for c in candidates]

            retriever = ParentRerankingRetriever(CachedChildren(), parent_of, CachedScorer(), 40)
            hits, trace = await retriever.retrieve_with_trace("cached-score-replay", top_k=4)
            expected = [h["chunk_id"] for h in record["service_hits"]]
            full_order = [r["candidate_id"] for r in sorted(saved.values(), key=lambda r: r["rerank_rank"])]
            if [h.chunk_id for h in hits] != expected or [r.candidate.chunk.chunk_id for r in trace.parents] != full_order:
                raise ValueError(f"순위 불일치: {record['qid']}")
            matched += 1
        counts[version] = matched
    return {"matched_top4_and_full_order": counts, "model_calls": 0, "api_calls": 0,
            "validation": "cached logits / original chunk hashes; not fresh numerical inference"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, help="58번 run 폴더 또는 원래 ce-parent-k40 폴더")
    parser.add_argument("--data-dir", type=Path, help="청크가 있는 RFP_DATA_DIR. 생략하면 현재 설정값")
    args = parser.parse_args()
    result = asyncio.run(replay(args.run, args.data_dir or load_settings().data_dir))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
