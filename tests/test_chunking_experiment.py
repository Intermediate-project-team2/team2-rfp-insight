import json
from types import SimpleNamespace

import pytest

from evaluation.chunking.compare import select
from evaluation.chunking.direct import restore
from evaluation.retrieval.chunk_lookup import ChunkLookup
from src.chunking import chunk_structure as cs
from src.chunking.chunk_common import INPUT, META
from src.chunking.experiment import MATRIX, dry_run, matrix, produce
from src.pipelines.chunking_experiment import verified


def fixture_docs():
    info = dict(doc_id="R001", doc="test", file_name="test", org="기관", biz="사업",
                duplicate_doc_ids=[], duplicate_file_names=[])
    texts = ["문장 하나. 다른 문장. " * 270,
             "| 요구사항 고유번호 | SFR-001 |\n| 요구사항 명칭 | 기능 |\n| 상세 | " + "반복 내용. " * 600 + " |",
             "| 항목 | 내용 |\n" + "\n".join(f"| {i} | {'항목' * 40} |" for i in range(45))]
    return [(info, {i: dict(page=i, doc="test", doc_id="R001", text=t, tables=[])
                    for i, t in enumerate(texts, 1)})]


@pytest.mark.parametrize("name", matrix()[1])
def test_conditions(name):
    docs = fixture_docs()
    condition = matrix()[1][name]
    chunks, quality = produce(docs, condition)
    assert not quality["errors"]
    assert len({c["chunk_id"] for c in chunks}) == len(chunks)
    if name == "E0":
        assert chunks == cs.chunk_doc(*docs[0])
    for parent, record in quality["overlap"].items():
        cap = condition["requirement_max_chars"] if "SFR" in parent else 1000
        assert record["target"] == cap * condition["overlap_percent"] // 100
        assert max(record["actual"]) <= record["target"]
        if "표" not in parent and record["target"]:
            assert max(record["actual"]) > 0


def test_config(tmp_path):
    config = tmp_path / "invalid.toml"
    config.write_text(MATRIX.read_text().replace("1800", "1000", 1))
    with pytest.raises(ValueError):
        matrix(config)


def test_selection():
    rows = [dict(id=k, complete=True, evidence_recall=.5, index_tokens=11)
            for k in matrix()[1] if not k.startswith("B")]
    with pytest.raises(ValueError):
        select(rows[:-1], "A")
    assert select(rows, "A")["id"] == "A-O10"
    rows[0]["index_tokens"] = 10
    assert select(rows, "A")["id"] == "E0"
    rows[1]["complete"] = False
    with pytest.raises(ValueError):
        select(rows, "A")


def test_dry_run(tmp_path, monkeypatch):
    import tiktoken
    monkeypatch.setattr(tiktoken, "get_encoding", lambda _: SimpleNamespace(name="test", encode_ordinary=list))
    for file in (INPUT, META):
        (tmp_path / file).parent.mkdir(parents=True)
    (tmp_path / META).write_text("doc_id,agency,project_name,file_name,duplicate_file_names\nR001,기관,사업,test,\n")
    (tmp_path / INPUT).write_text("\n".join(json.dumps(page) for page in fixture_docs()[0][1].values()))
    folder = tmp_path / "11-chunk-a-r20"
    dry_run(tmp_path, folder, "A-R20")
    rows, _ = verified(folder, "A-R20")
    with pytest.raises(FileExistsError):
        dry_run(tmp_path, folder, "A-R20")
    (folder / "chunks.jsonl").write_text("{}")
    with pytest.raises(ValueError):
        verified(folder, "A-R20")
    lookup = ChunkLookup(rows)
    hit = dict(chunk_id=rows[0]["chunk_id"], doc_id="R001", page_start=1, page_end=1, score=1, rank=1)
    row = dict(scenario="full", service_error=None, k=4, service_hits=[hit])
    assert restore(row, lookup)[0].text == rows[0]["text"].split("\n", 1)[1]
    with pytest.raises(ValueError):
        restore(dict(row, scenario="diagnostic"), lookup)


def test_section_overlap_does_not_insert_newline():
    text = "가나다라마바사" * 500
    parts = cs.split_section({1: {"text": text}}, [(1, 0, len(text), [])], 1000, target=200)
    for (before, _), (after, _) in zip(parts, parts[1:]):
        assert before[-1][3] - after[0][2] == 200
        assert len(after) == 1


def test_required_header_over_limit():
    with pytest.raises(ValueError, match="헤더"):
        cs.chunk_doc(*fixture_docs()[0], mx=1)


def test_table_overlap_ignores_header():
    lines = ["| 머리 |"] + [f"| {i:03} |" for i in range(24)]
    text = "\n".join(lines)
    offset = 0
    rows = []
    for line in lines:
        rows.append((1, offset, offset + len(line), ["table"]))
        offset += len(line) + 1
    excluded = set()
    parts = cs.split_table({1: {"text": text}}, rows, 70, [0], target=14, excluded=excluded)
    assert len(parts) > 1
    assert list(cs.overlap.measured(parts, excluded))[1] == 14
    assert all(cs.C.size(segs) <= 70 for segs, _ in parts)
