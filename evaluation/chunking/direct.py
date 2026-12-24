"""서비스 Top-4 검색 결과를 고정하고 생성 평가에 재사용한다."""
import json
from functools import partial
from statistics import fmean

from evaluation.retrieval.baseline import search_chroma
from evaluation.retrieval.dataset import load_v1
from evaluation.retrieval.evaluate import evaluate, rescore
from evaluation.retrieval.scoring import summarize_scores
from src.chunking.experiment import digest, read, save
from src.retrieval.context import format_context
from src.retrieval.contract import RetrievedChunk


def questions(directory, lookup, docs):
    dataset = load_v1(directory)
    cases = [c for c in dataset.baseline if all(lookup.canonical(d) in docs
                                               for d in c.label.relevant_doc_ids)]
    if not cases:
        raise ValueError("정답 문서를 모두 포함하는 V1 문항 없음")
    ids = [c.qid for c in cases]
    excluded = {c.qid: c.exclusion or "평가 범위 외 또는 정답 문서 누락"
                for c in dataset.cases if c.qid not in ids}
    files = ("v1_questions_50.json", "v1_retrieval_labels.json", "v1_questions_50.sha256")
    return cases, dict(qids=ids, excluded=excluded, hashes={f: digest(directory / f) for f in files})


def restore(row, lookup):
    if row["scenario"] != "full" or row["service_error"] or row["k"] != 4:
        raise ValueError("성공한 full Top-4만 재사용 가능")
    hits = []
    for rank, raw in enumerate(row["service_hits"], 1):
        if rank != raw["rank"] or rank > 4:
            raise ValueError("검색 순위 오류")
        hit = RetrievedChunk(**raw, text="")
        hits.append(hit.model_copy(update={"text": lookup.resolve(hit).body}))
    return hits


async def retrieve(folder, cases, cohort, lookup, docs, retriever, threshold, spec):
    import tiktoken
    encoder = tiktoken.get_encoding("cl100k_base")
    search = partial(search_chroma, retriever, documents=docs, threshold=threshold)
    output = folder / "retrieval"
    output.mkdir()
    save(output / "cohort.json", cohort)
    await evaluate(cases, lookup, search, 4, output / "k4")
    rows = []
    records = output / "records.jsonl"
    with records.open("x", encoding="utf-8") as dest:
        for line in (output / "k4/per_question.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["scenario"] != "full":
                continue
            row["context_tokens"] = None
            if not row["service_error"]:
                hits = restore(row, lookup)
                row["context_tokens"] = len(encoder.encode_ordinary(format_context(hits, docs)))
                row["source_spans"] = [lookup.resolve(h).spans for h in hits]
            rows.append(row)
            dest.write(json.dumps(row, ensure_ascii=False) + "\n")
    scores = summarize_scores([rescore(row) for row in rows])
    tokens = [row["context_tokens"] for row in rows if row["context_tokens"] is not None]
    quality = read(folder / "quality.json")
    metrics = dict(id=read(folder / "manifest.json")["id"], questions=len(rows),
                   complete=scores["evidence_recall"]["count"] == len(cases),
                   collection=spec.name, records=digest(records), cohort=digest(output / "cohort.json"),
                   chunks=spec.chunk_count, index_tokens=quality["index_tokens"],
                   estimated_usd=quality["estimated_usd"], returned_tokens=fmean(tokens) if tokens else None,
                   **{name: stat["mean"] for name, stat in scores.items()})
    save(folder / "metrics.json", metrics)
    return metrics


def generate(folder, settings, cases, cohort, lookup, docs, spec):
    import os
    from dotenv import dotenv_values
    from evaluation.generation import baseline
    from src.config import PROJECT_ROOT
    from src.llm.client import create_llm

    baseline.check_tracing_off(os.environ, dotenv_values(PROJECT_ROOT / ".env", interpolate=False))
    records = folder / "retrieval/records.jsonl"
    metrics = read(folder / "metrics.json")
    if (metrics["collection"] != spec.name or metrics["records"] != digest(records)
            or read(folder / "retrieval/cohort.json") != cohort):
        raise ValueError("검색 입력 또는 결과 변경")
    rows = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()]
    if [r["qid"] for r in rows] != cohort["qids"]:
        raise ValueError("문항 불일치")
    hits = {c.qid: restore(r, lookup) for c, r in zip(cases, rows, strict=True)}
    path = settings.data_dir / "evaluation/v1/v1_questions_50.json"
    by_id = {item["qid"]: item for item in baseline.load_questions(path)}
    items = [by_id[q] for q in cohort["qids"]]
    llm = create_llm(settings.llm, openai_api_key=settings.openai_api_key,
                     local_base_url=settings.local_llm_base_url)
    output = folder / "generation"
    output.mkdir()
    baseline.save_run_info(run_dir=output, run_id=folder.name, settings=settings,
                           changed=f"chunking {metrics['id']} full@4", question_set="V1",
                           question_set_path=path, chunk_data_path=folder / "chunks.jsonl",
                           questions=items, limit=None, spec=spec)
    save(output / "chunking_cohort.json", cohort)
    baseline.run_evaluation(llm, None, items, settings, output, docs, hits_by_qid=hits)
