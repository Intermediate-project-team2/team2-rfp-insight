"""외부 서비스를 호출하지 않는 실제 V0 전수 회귀 검증."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
import importlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from zipfile import ZipFile

PACKAGE = Path(__file__).resolve().parent
REFS = dict(baseline="44222a585750eab98b1743618967f1d8b8b75f12", generation="6980b6bb824e90ab190717b2c5f09e8a32870d82",
            retrieval="572fdf979b963d8bad089a3a1f7503d09574956a")

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def switch(name):
    for key in tuple(sys.modules):
        if key.split(".")[0] in {"evaluation","src"}:
            del sys.modules[key]
    sys.path[:] = [i for i in sys.path if i not in [str(ROOT / n) for n in REFS]]
    sys.path.insert(0,str(ROOT/name))
    return ROOT/name

def fake_module(name, **attrs):
    module = ModuleType(name)
    vars(module).update(attrs)
    sys.modules[name] = module

def rejects(func, expected):
    try:
        func()
    except ValueError as error:
        assert expected in str(error), str(error)
        return
    raise AssertionError(expected)

def baseline_check(work):
    branch = switch("baseline")
    fake_module("openai", APIError=type("APIError",(Exception,),{}))
    fake_module("src.llm.client",create_llm=lambda *a,**kw: None)
    fake_module("src.vectorstore.memory",build_store=lambda *a,**kw: None)
    mod = importlib.import_module("evaluation.generation_baseline")
    from evaluation.question_sets import search_query
    queries,prompts = [],[]
    def retrieve(query):
        queries.append(query)
        return []
    def generate(messages):
        item=active[len(prompts)]
        prompts.append(messages)
        return SimpleNamespace(text=item["reference_answer"],usage_metadata={})
    settings=SimpleNamespace(data_dir=work,config_file=branch/"configs/baseline.toml",
                             llm=SimpleNamespace(model="offline-reference",model_dump=lambda:{}),
                             retrieval=SimpleNamespace(top_k=5,model_dump=lambda:{}),
                             openai_api_key=None,local_llm_base_url=None)
    mod.load_settings=lambda:settings
    mod.create_llm=lambda *a,**kw: SimpleNamespace(invoke=generate)
    mod.create_retriever=lambda *a,**kw: SimpleNamespace(invoke=retrieve)
    folder = work / "evaluation/v0"
    folder.mkdir(parents=True)
    name = "v0_questions_50.json"
    shutil.copy2(branch / "data/evaluation/v0" / name, folder / name)
    active = read(folder / name)
    with redirect_stdout(StringIO()):
        mod.main(["--run", "v0-local", "--changed", "offline fixture", "--question-set", "V0"])
    run = work / "evaluation/runs/v0-local"
    assert read(run / "run_info.json")["question_set_sha256"] == digest(folder / name)
    records = read_lines(run / "answers.jsonl")
    assert len(records) == len(queries) == len(prompts) == 50
    for item, record, query, prompt in zip(active, records, queries, prompts, strict=True):
        assert item["version"] == "V0" and item["qid"].startswith("V0-")
        assert record["qid"] == item["qid"]
        assert record["question_set"] == "V0" and record["error"] is None
        assert query == search_query(item["question"], item["history"])
        assert prompt[1:-1] == [
            ("human" if turn["role"] == "user" else "ai", turn["content"])
            for turn in item["history"]
        ]
        assert prompt[-1][1].endswith(item["question"])
    assert sum(bool(item["history"]) for item in active) == 10


def generation_check(work):
    branch=switch("generation")
    from evaluation.generation import files,prompts
    from evaluation.generation import __main__ as cli

    cli.load_settings = lambda: SimpleNamespace(data_dir=work)
    cli.CONFIG_PATH = branch / "configs/generation_judge.json"
    run = work / "evaluation/runs/v0-local"
    questions = files.load_questions(files.question_set_path(work, "V0"), "V0")
    reference_ids = {row["qid"] for row in read(branch / "data/evaluation/v1/v1_questions_50.json")}
    assert list(questions) == [item["qid"] for item in read(files.question_set_path(work, "V0"))]
    assert len(questions) == len(reference_ids) == 50
    assert questions.keys().isdisjoint(reference_ids)

    answers, warnings = files.load_answers(run / "answers.jsonl", questions, question_set="V0")
    assert not warnings
    foreign = work / "foreign-answer.jsonl"
    record = read_lines(run / "answers.jsonl")[0]
    foreign.write_text(json.dumps(dict(record, question_set="V1")) + "\n", encoding="utf8")
    rejects(lambda: files.load_answers(foreign, questions, question_set="V0"), "실행 질문셋")
    with (run / "overrides.jsonl").open("w", encoding="utf8") as output:
        for qid, question in questions.items():
            judge_prompt = prompts.build_judge_prompt(question, answers[qid])
            assert all(turn["content"] in judge_prompt for turn in question.history)
            refuse = question.expected_behavior == "no_answer"
            override = dict(
                qid=qid,
                refused=refuse,
                must_not_hit=False,
                matched_key_facts=[] if refuse else list(range(1, len(question.key_facts) + 1)),
                faithful=None if refuse else True,
                context_kept=True if question.history else None,
            )
            output.write(json.dumps(override) + "\n")
    with redirect_stdout(StringIO()):
        assert cli.main(["score", "--run", run.name, "--no-call"], environ={}) == 0
    result = read(run / "summary.json")
    assert result["counts"]["scored"] == 50
    assert [result["denominators"][key] for key in ("accuracy", "correct_refusal", "context_kept")] == [42, 8, 10]
    assert all(result["metrics"][key] == 100 for key in ("accuracy_pct", "correct_refusal_pct", "context_kept_pct"))
    assert result["cost_usd"]["judge"] == 0
    result.pop("v1_ready", None)
    return result


def retrieval_check(work):
    branch=switch("retrieval")
    from evaluation.analysis import analyze
    from evaluation.chunk_lookup import ChunkLookup
    from evaluation.dataset import load_v0
    from evaluation.evaluate import evaluate,rescore,summarize_file
    from evaluation import experiment
    from evaluation.matching import _v0_visible_text
    from evaluation.question_sets import search_query
    from src.retrieval.contract import RetrievedChunk
    cases=load_v0().cases
    assert [case.qid for case in cases] == [item["qid"] for item in read(branch / "data/evaluation/v0/v0_questions_50.json")]
    assert len(cases)==50 and next(c for c in cases if c.qid=="V0-C-09").exclusion is None
    lookup=ChunkLookup.from_jsonl(CHUNKS,digest(CHUNKS))
    by_page=defaultdict(list)
    for chunk in lookup._chunks.values():
        for page in set(chunk.pages+chunk.also_pages):
            by_page[chunk.doc_id,page].append(chunk)

    def hit(chunk):
        return RetrievedChunk(chunk_id=chunk.chunk_id,doc_id=chunk.doc_id,text=chunk.text,
                              page_start=min(chunk.pages),page_end=max(chunk.pages),score=1.)
    oracle={}
    citations=0
    for case in cases:
        found={}
        for cite in case.evidence:
            chunk=next(c for c in by_page[cite.doc_id,cite.page]
                       if _v0_visible_text(cite.quote) in _v0_visible_text(c.body))
            found[chunk.chunk_id]=hit(chunk)
            citations+=1
        oracle[search_query(case.search.question,case.search.history)]=list(found.values())
    assert citations==94
    seen=Counter()
    def oracle_search(query,filters,timing):
        assert not filters
        seen[query]+=1
        return oracle[query][:timing.k]
    run=work/"retrieval-oracle"
    evaluate(cases,lookup,oracle_search,5,run)
    rows=read_lines(run/"per_question.jsonl")
    assert len(rows)==len(seen)==50 and set(seen.values())=={2}
    assert all(row["question_set"]=="V0" for row in rows)
    mixed=work/"mixed-search.jsonl"
    mixed.write_text(json.dumps(rows[0])+"\n"+json.dumps(dict(rows[1],question_set="V1"))+"\n",
                     encoding="utf8")
    rejects(lambda:summarize_file(mixed,work/"mixed.csv"),"별도로 집계")
    assert sum(bool(c.search.history) for c in cases)==10
    assert next(r for r in rows if r["qid"]=="V0-C-09")["score"]["evidence_recall"]==1
    assert sum(r["score"]["evidence_recall"]==1 for r in rows)==42
    assert all(rescore(r).evidence_recall==r["score"]["evidence_recall"] for r in rows)
    # CLI의 V0 선택과 K별 전수 연결도 검사한다. 외부 색인만 모의 객체로 대체한다.
    store=SimpleNamespace(_collection=SimpleNamespace(name="offline-fixture"),
                          get=lambda **options:{"embeddings":[[0.0]]})
    fake_module("src.vectorstore.memory",build_store=lambda chunks,embeddings:store)
    experiment.search_chroma=lambda store,query,filters,timing:oracle_search(query,filters,timing)
    experiment.version=lambda package:"offline-fixture"
    cli_run=work/"retrieval-cli"
    with redirect_stdout(StringIO()):
        experiment.main(["--question-set","V0","--structure",str(CHUNKS),
                         "--data-dir",str(branch/"data"),"--output",str(cli_run)])
    selected=read(cli_run/"config.json")
    cli_rows=read_lines(cli_run/"records.jsonl")
    assert selected["question_set"]=="V0" and selected["questions"]==50
    assert len(cli_rows)==50*len(experiment.SERVICE_K)
    assert all(r["question_set"]=="V0" for r in cli_rows)

    # 정답을 사용하지 않는 로컬 검색은 위 채점 경로 시험과 별도로 측정한다.
    def tokens(text):
        words=re.findall(r"[가-힣A-Za-z0-9]+",unicodedata.normalize("NFKC",text).lower())
        return Counter(s for w in words for s in ([w] if len(w)<3 else [w[i:i+2] for i in range(len(w)-1)]))
    posting=defaultdict(list)
    sizes={}
    for c in lookup._chunks.values():
        terms=tokens(c.body)
        sizes[c.chunk_id]=max(1,len(terms))
        for term,count in terms.items():
            posting[term].append((c.chunk_id,count))
    rankings={}
    def lexical(query,filters,timing):
        assert not filters
        if query not in rankings:
            scores=defaultdict(float)
            for term,query_count in tokens(query).items():
                candidates=posting[term]
                idf=math.log1p(len(sizes)/(1+len(candidates)))
                for chunk_id,count in candidates:
                    scores[chunk_id]+=(1+math.log(count))*idf*(1+math.log(query_count))
            rankings[query]=sorted(scores,key=lambda cid:(-scores[cid]/math.sqrt(sizes[cid]),cid))
        return [hit(lookup._chunks[cid]) for cid in rankings[query][:timing.k]]
    run=work/"retrieval-local-lexical"
    summaries=evaluate(cases,lookup,lexical,5,run)
    rows=read_lines(run/"per_question.jsonl")
    assert len(rows)==len(rankings)==50
    for row in rows:
        row["service_doc_ids"]=[h["doc_id"] for h in row["service_hits"]]
        row["context_tokens"]=None
    analyze(rows,run)
    measured=next(s for s in summaries if s["scenario"]=="full" and s["category"]=="all")
    assert measured["questions"]==50 and measured["evidence_recall_count"]==42
    return dict(oracle_supported=42,no_answer=8,quotes=citations,cli_rows=len(cli_rows),lexical_at_5=measured)

def prepare(root, repo, v0_dir):
    for branch, ref in REFS.items():
        snapshot = root / branch
        archive_bytes = subprocess.check_output(["git", "archive", "--format=zip", ref], cwd=repo)
        with ZipFile(BytesIO(archive_bytes)) as archive:
            archive.extractall(snapshot)
        source_root = PACKAGE / "sources"
        for source_set in ("shared", branch):
            source_dir = source_root / source_set
            sources = sorted(source_dir.rglob("*.py"))
            if not sources:
                raise ValueError(f"평가 코드 폴더가 비어 있습니다: {source_dir}")
            for source in sources:
                destination = snapshot / source.relative_to(source_dir)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
        target = snapshot / "data/evaluation/v0"
        target.mkdir(exist_ok=True)
        name = "v0_questions_50.json"
        shutil.copy2(v0_dir / name, target / name)
        assert digest(v0_dir / name) == digest(target / name)
        for name in ("v1_questions_50.json", "README.md"):
            path = f"data/evaluation/v1/{name}"
            original = subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=repo)
            assert (snapshot / path).read_bytes().replace(b"\r\n", b"\n") == original.replace(b"\r\n", b"\n")

def main():
    parser = argparse.ArgumentParser(description="팀 저장소 밖의 격리 사본에서 V0 평가를 검증합니다.")
    parser.add_argument("--repo", required=True, type=Path, help="팀 Git 저장소 위치")
    parser.add_argument("--v0-dir", required=True, type=Path, help="V0 질문 JSON이 있는 위치")
    parser.add_argument("--chunks", required=True, type=Path, help="구조 청크 JSONL")
    parser.add_argument("--output", type=Path, default=Path("v0_eval_results.json"))
    args = parser.parse_args()
    global ROOT, CHUNKS
    repo, v0_dir, CHUNKS = (getattr(args, name).resolve() for name in ("repo", "v0_dir", "chunks"))
    output = args.output.resolve()
    if repo == output or repo in output.parents:
        parser.error("--output은 팀 저장소 밖이어야 합니다.")
    if output.exists():
        parser.error("다른 결과 파일 경로를 지정하세요. 기존 결과는 보존합니다.")
    team_files = [
        repo / "data/evaluation/v1/README.md", repo / "data/evaluation/v1/v1_questions_50.json",
        repo / "data/evaluation/v0/v0_questions_50.json", repo / "data/evaluation/v0/v0_questions_view.html",
    ]
    protected = {p: digest(p) for p in team_files if p.is_file()}
    with tempfile.TemporaryDirectory(prefix="v0-eval-") as directory:
        ROOT = Path(directory)
        prepare(ROOT, repo, v0_dir)
        work = ROOT / "run"
        work.mkdir()
        baseline_check(work)
        generation = generation_check(work)
        retrieval = retrieval_check(work)
    assert protected == {p: digest(p) for p in protected}
    result = dict(generation_fixture=generation, retrieval=retrieval, team_files_unchanged=True, external_calls=0, v1_id_collisions=0)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("모의 채점:", generation["counts"]["scored"])
    print("검색 검증:", retrieval)
    print("검증 결과:", output)

if __name__ == "__main__":
    main()
