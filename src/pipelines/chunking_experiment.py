"""구조 청킹 실험의 공통 CLI. 비용이 발생하는 단계는 각각 명시적으로 실행한다."""
import argparse
import asyncio
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from evaluation import runs
from evaluation.chunking.compare import report
from evaluation.chunking.direct import generate, questions, retrieve
from evaluation.retrieval.chunk_lookup import ChunkLookup
from src.chunking.embedding_input import read_structure
from src.chunking.experiment import BASE, MATRIX, digest, dry_run, matrix, read, resolved
from src.config import PROJECT_ROOT, load_settings, load_override_file, VectorStoreConfig
from src.vectorstore.documents import structure_documents


def run_name(name, number):
    if name not in matrix()[1] or not 1 <= number <= 999999:
        raise ValueError("실험 ID 또는 번호 오류")
    return runs.check_name(f"{number:02}-chunk-{name.lower()}")


def verified(folder, name):
    manifest = read(folder / "manifest.json")
    rows, sha = read_structure(folder / "chunks.jsonl")
    config = resolved(name, folder.name)
    if (manifest["id"] != name or manifest["run"] != folder.name or manifest["status"] != "dry-run"
            or manifest["inputs"][MATRIX.name] != digest(MATRIX)
            or manifest["chunks"] != sha or manifest["quality"] != digest(folder / "quality.json")
            or read(folder / "quality.json")["errors"] or digest(BASE) != manifest["inputs"][BASE.name]
            or (folder / "setting.toml").read_text(encoding="utf-8") != config.partition("[experiment]")[0]
            or (folder / "resolved_config.toml").read_text(encoding="utf-8") != config):
        raise ValueError("품질 검사 실패 또는 실험 설정·파일 변경")
    return rows, sha


def run(stage, settings, name, number, root=PROJECT_ROOT, override=None):
    folder = runs.experiment_dir(settings.data_dir, run_name(name, number))
    if settings.config_file.resolve() != BASE.resolve():
        raise ValueError("RFP_CONFIG_FILE은 configs/01-baseline.toml로 고정하세요")
    if stage == "dry-run":
        return dry_run(root, folder, name, override)
    rows, sha = verified(folder, name)
    chunks = structure_documents(rows, settings.chunking.method)
    docs = {d.metadata["doc_id"]: d.metadata for d in chunks}
    lookup = ChunkLookup(rows)
    cases, cohort = questions(settings.data_dir / "evaluation/v1", lookup, docs)
    settings = replace(settings, vectorstore=VectorStoreConfig(collection_name=f"rfp-structure-v2-{folder.name}"))
    from src.vectorstore import chroma
    from src.vectorstore.index import index_spec, prepare_index
    if stage == "generate":
        return generate(folder, settings, cases, cohort, lookup, docs, index_spec(settings, sha, len(rows)))
    if stage not in ("index", "direct"):
        raise ValueError(stage)
    with prepare_index(settings, True, sha, len(rows)) as (client, spec, embeddings):
        if stage == "index":
            return chroma.index_documents(client, spec, chunks, embeddings)
        from src.retrieval.chroma_retriever import ChromaRetriever
        retriever = ChromaRetriever(chroma.open_store(client, spec, embeddings), lookup.aliases)
        return asyncio.run(retrieve(folder, cases, cohort, lookup, docs, retriever,
                                    settings.retrieval.metadata_similarity_threshold, spec))


def launch(stage, name, number, root=PROJECT_ROOT):
    """Jupyter의 이벤트 루프와 독립적으로 CLI 단계를 실행한다."""
    run_id = run_name(name, number)
    if stage in ("estimate", "score"):
        command = ["evaluation.generation", stage, "--run", run_id]
        if stage == "score":
            command.append("--yes")
    else:
        command = ["src.pipelines.chunking_experiment", stage, "--id", name,
                   "--number", str(number), "--root", str(root.resolve())]
    subprocess.run([sys.executable, "-m", *command], check=True, cwd=PROJECT_ROOT)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["validate", "dry-run", "index", "direct", "generate", "select"])
    cli.add_argument("--id", choices=matrix()[1])
    cli.add_argument("--number", type=int)
    cli.add_argument("--root", type=Path, default=PROJECT_ROOT)
    cli.add_argument("--group", choices=["A", "B"])
    cli.add_argument("--runs", nargs=8)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.stage == "validate":
        for name in matrix()[1]:
            resolved(name, "validate")
        print("직접 검색 16조건 확인")
        return
    settings = load_settings()
    if args.stage == "select":
        if not (args.runs and args.group and args.output):
            cli.error("--runs, --group, --output 필요")
        print(report([runs.experiment_dir(settings.data_dir, r) for r in args.runs], args.group, args.output))
        return
    if not args.id or args.number is None:
        cli.error("--id, --number 필요")
    result = run(args.stage, settings, args.id, args.number, args.root, load_override_file())
    if args.stage == "dry-run":
        print({k: v for k, v in result.items() if k != "overlap"})
        if result["errors"]:
            cli.error("품질 검사 실패")
    else:
        print(result)


if __name__ == "__main__":
    main()
