"""실험 전용 TOML 검증 및 외부 서비스가 필요 없는 청킹 단계."""
import hashlib
import json
import platform
import subprocess
import tomllib
from datetime import date
from importlib.metadata import version

from src.config import PROJECT_ROOT, load_config_file
from src.vectorstore.documents import structure_documents
from . import chunk_structure as structure, check_chunks
from .chunk_common import INPUT, META, load, write

MATRIX = PROJECT_ROOT / "configs/experiments/chunking/matrix.toml"
BASE = PROJECT_ROOT / "configs/01-baseline.toml"
BLOCKERS = ("빠진 문서", "넣으면 안 되는 문서", "청크 번호 중복", "길이 상한 초과",
            "번호·파일명 불일치", "원문과 다른 청크", "쪽 번호가 틀린 청크", "누락 글자",
            "청크에 없는 표 ID", "청크에 없는 요구사항 번호", "번호 없는 요구사항 조각")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def matrix(path=MATRIX):
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    common = raw["common"]
    fixed = dict(body_max_chars=1000, table_max_chars=1000, mode="direct",
                 context_source="retrieval_results")
    if set(raw) != {"common", "conditions"}:
        raise ValueError("common, conditions 두 섹션만 허용")
    if common != fixed:
        rate = common.get("usd_per_million")
        if (type(rate) not in (float, int) or
                not 0 <= rate < float("inf") or common != dict(fixed, usd_per_million=rate,
                                                             price_date=common.get("price_date"))):
            raise ValueError("공통 조건 또는 비용 설정 오류")
        date.fromisoformat(common["price_date"])
    expected = {}
    for group, limit in (("A", 1800), ("B", 1000)):
        for key, splitter in (("O", "original"), ("R", "recursive")):
            for rate in (0, 10, 20, 30):
                name = f"{group}-{key}{rate:02}"
                expected["E0" if name == "A-O00" else name] = dict(
                    requirement_max_chars=limit, splitter=splitter, overlap_percent=rate)
    if json.dumps(raw["conditions"], sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("직접 검색 16조건과 실험 ID 불일치")
    return common, raw["conditions"]


def resolved(name, run):
    common, conditions = matrix()
    base = load_config_file(BASE)
    if base.retrieval.top_k != 4 or base.chunking.method != "structure_v2":
        raise ValueError("Structure V2, K=4 기준 설정 필요")
    sections = base.model_dump()
    sections["vectorstore"]["collection_name"] = f"rfp-structure-v2-{run}"
    sections["experiment"] = dict(id=name, **common, **conditions[name])
    return "".join(f"[{section}]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in values.items())
                   for section, values in sections.items())


def requirement_spans(items):
    groups = {}
    for item in items:
        if item["chunk_type"] == "requirement":
            groups.setdefault(item["parent_id"], []).append(item["spans"])
    return groups


def produce(docs, condition):
    audit, chunks = {}, []
    limit = condition["requirement_max_chars"]
    changed = 0
    for info, pages in docs:
        result = structure.chunk_doc(info, pages, mx_req=limit,
                                     recursive=condition["splitter"] == "recursive",
                                     overlap_percent=condition["overlap_percent"], audit=audit)
        if limit != 1800 or condition["overlap_percent"] or condition["splitter"] != "original":
            baseline = requirement_spans(structure.chunk_doc(info, pages))
            current = requirement_spans(result)
            changed += sum(current.get(k) != baseline.get(k) for k in current.keys() | baseline.keys())
        for c in result:
            for _, page, a, b in c["spans"] + c.get("also_spans", []):
                if page not in pages or not 0 <= a < b <= len(pages[page]["text"]):
                    raise ValueError(f"잘못된 원문 위치 {c['chunk_id']}")
        chunks.extend(result)
    if not chunks:
        raise ValueError("청크 없음")
    quality = check_chunks.check(docs, chunks, lambda c: limit if c["chunk_type"] == "requirement" else 1000)
    quality["errors"] = [key for key in BLOCKERS if quality.get(key)]
    quality["changed_requirements"] = changed
    quality["overlap"] = audit
    return chunks, quality


def dry_run(root, folder, name, override=None):
    import tiktoken
    common, conditions = matrix()
    config = resolved(name, folder.name)
    boundary = structure.find_override_file(override)
    if not boundary:
        raise FileNotFoundError("boundary_overrides.csv")
    inputs = {p.name: digest(p) for p in (root / INPUT, root / META, boundary, BASE, MATRIX)}
    if folder.exists():
        raise FileExistsError(folder)
    docs = load(root)
    overrides = structure.load_overrides(boundary)
    modules = {structure, check_chunks.CS}
    old = {m: (m.OVERRIDES, m.BOUNDARY_LOG) for m in modules}
    try:
        for m in modules:
            m.OVERRIDES, m.BOUNDARY_LOG = overrides, []
        chunks, quality = produce(docs, conditions[name])
    finally:
        for m, state in old.items():
            m.OVERRIDES, m.BOUNDARY_LOG = state
    documents = structure_documents(chunks, "structure_v2")
    if load_config_file(BASE).embedding.model != "text-embedding-3-small":
        raise ValueError("임베딩 모델 변경 시 토크나이저 재검토 필요")
    encoder = tiktoken.get_encoding("cl100k_base")
    tokens = sum(len(encoder.encode_ordinary(c.page_content)) for c in documents)
    rate = common.get("usd_per_million")
    quality.update(index_tokens=tokens, tokenizer=encoder.name, billed_tokens=None,
                   estimated_usd=None if rate is None else rate * tokens / 1e6,
                   cost_note="실제 청구량 미측정" if rate is not None else "단가 미설정, 실제 청구량 미측정")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "resolved_config.toml").write_text(config, encoding="utf-8")
    (folder / "setting.toml").write_text(config.partition("[experiment]")[0], encoding="utf-8")
    write(folder / "chunks.jsonl", chunks)
    save(folder / "quality.json", quality)
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, capture_output=True, text=True)
    save(folder / "manifest.json", dict(id=name, run=folder.name, inputs=inputs,
         dependencies={p.name: digest(p) for p in PROJECT_ROOT.glob("requirements*.txt")},
         tiktoken=version("tiktoken"), python=platform.python_version(), commit=git.stdout.strip(),
         docs=[i["doc_id"] for i, _ in docs],
         chunks=digest(folder / "chunks.jsonl"), quality=digest(folder / "quality.json"),
         status="failed" if quality["errors"] else "dry-run"))
    return quality
