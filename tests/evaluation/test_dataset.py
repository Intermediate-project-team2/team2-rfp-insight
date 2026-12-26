"""검색 평가 데이터 로더가 질문과 라벨을 올바르게 연결하는지 테스트한다.

임시 라벨로 중복 ID, 잘못된 근거 참조, 원본 변경을 탐지하는지 확인한다.
초기 평가 대상 선정과 정답 정보의 검색 입력 유입 방지도
검증한다. 로컬 V1 라벨 파일이 있으면 실제 문항별 처리 결과도 확인한다.
"""

import hashlib
import json

import pytest

from evaluation.retrieval.dataset import load_v0, load_v1
from src import config


@pytest.fixture
def source(tmp_path, v1_dir):
    """로컬 비공개 라벨 없이도 실제 질문 구조로 검증한다."""
    raw = (v1_dir / "v1_questions_50.json").read_bytes()
    (tmp_path / "v1_questions_50.json").write_bytes(raw)
    (tmp_path / "v1_questions_50.sha256").write_text(hashlib.sha256(raw).hexdigest())
    labels = []
    for row in json.loads(raw):
        mode = {"M": "multi_document", "C": "conversational"}.get(row["qid"][3], "standard")
        evidence = row["evidence"]
        if row["answerable"] == "no":
            mode, evidence = "no_answer", []
        if row["qid"] == "V1-C-09":
            mode, evidence = "no_retrieval", []
        labels.append({"qid": row["qid"], "retrieval": {
            "evaluation_mode": mode,
            "relevant_doc_ids": sorted({e["doc_id"] for e in evidence}),
            "evidence_groups": [
                {"group_id": f"G{i}", "description": "테스트", "evidence_indices": [i],
                 "match_type": "all"} for i in range(len(evidence))
            ],
            "filters": {}, "filter_source": None, "standalone_question": None,
            "retrieval_tags": [],
        }})
    return labels


def write_labels(directory, labels):
    (directory / "v1_retrieval_labels.json").write_text(json.dumps(labels))


def test_join_by_id_and_isolation(tmp_path, source):
    source[0]["retrieval"].update(filters={"agency": "정답"}, filter_source="ground_truth")
    write_labels(tmp_path, source[::-1])
    dataset = load_v1(tmp_path)
    assert len(dataset.cases) == 50
    assert len(dataset.baseline) == 30
    assert dataset.exclusions == {"no_answer": 8, "no_retrieval": 1, "review_min_key_facts": 2}
    first = dataset.baseline[0]
    assert first.qid == "V1-F-01"
    assert first.search.filters == {}
    assert set(vars(first.search)) == {"question", "history", "filters"}
    assert first.label.relevant_doc_ids == ["R073"]


@pytest.mark.parametrize("change", [
    {"match_type": "none"}, {"evidence_indices": []}, {"evidence_indices": [1]},
    {"evidence_indices": [-1]}, {"evidence_indices": [0, 0]}, {"evidence_indices": [True]},
])
def test_bad_group(tmp_path, source, change):
    source[0]["retrieval"]["evidence_groups"][0].update(change)
    write_labels(tmp_path, source)
    with pytest.raises(ValueError):
        load_v1(tmp_path)


@pytest.mark.parametrize("case", ["duplicate", "missing", "doc", "groups", "mode", "filter", "hash"])
def test_invalid_data(tmp_path, source, case):
    label = source[0]["retrieval"]
    if case == "duplicate":
        source.append(source[0])
    elif case == "missing":
        source.pop()
    elif case == "doc":
        label["relevant_doc_ids"] = ["R999"]
    elif case == "groups":
        label["evidence_groups"] *= 2
    elif case == "mode":
        label["evaluation_mode"] = "multi_document"
    elif case == "filter":
        label["filters"] = {"title": "사업"}
    else:
        (tmp_path / "v1_questions_50.sha256").write_text("changed")
    write_labels(tmp_path, source)
    with pytest.raises(ValueError):
        load_v1(tmp_path)


def test_incomplete_label(tmp_path, source):
    source[0]["retrieval"]["evidence_groups"] = []
    write_labels(tmp_path, source)
    dataset = load_v1(tmp_path)
    assert dataset.exclusions["incomplete"] == 1
    assert len(dataset.baseline) == 29


def test_local_v1_labels(v1_dir):
    if not (v1_dir / "v1_retrieval_labels.json").exists():
        pytest.skip("로컬 V1 검색 라벨이 없는 환경")
    dataset = load_v1(v1_dir)
    assert len(dataset.baseline) == 30
    assert not dataset.exclusions["incomplete"]
    by_id = {c.qid: c for c in dataset.cases}
    assert by_id["V1-F-08"].label.evidence_groups[0].match_type == "any"
    assert len(by_id["V1-M-01"].label.evidence_groups) == 4
    assert not by_id["V1-N-06"].label.evidence_groups
    assert by_id["V1-N-10"].label.relevant_doc_ids == ["R091"]
    assert by_id["V1-C-09"].exclusion == "no_retrieval"


V0_DIR = config.PROJECT_ROOT / "data/evaluation/v0"


def copy_v0(directory):
    for name in ("v0_questions_50.json", "v0_questions_50.sha256", "v0_retrieval_labels.json"):
        (directory / name).write_bytes((V0_DIR / name).read_bytes())
    return json.loads((directory / "v0_retrieval_labels.json").read_text(encoding="utf-8"))


def test_v0_labels():
    dataset = load_v0(V0_DIR)
    assert len(dataset.baseline) == 30
    assert dataset.exclusions == {"no_answer": 8}
    assert all(c.pdf_quotes and not c.search.filters for c in dataset.cases)
    groups = {c.qid: [(g.match_type, g.evidence_indices) for g in c.label.evidence_groups] for c in dataset.cases}
    assert groups["V0-S-06"][0] == ("all", [0, 1])           # 실적 구간과 점수는 함께 있어야 뜻이 된다
    assert ("any", [0, 1]) in groups["V0-C-03"]              # 현지 상주일수는 두 곳 중 한 곳이면 된다
    assert [2] not in [i for _, i in groups["V0-M-10"]]      # 질문이 묻는 사업개요가 아닌 조항
    # 질문에 있는 인용 중 라벨이 쓰지 않는 것은 의도한 3개뿐이다
    unused = {(c.qid, i) for c in dataset.cases
              for i in set(range(len(c.evidence))) - {i for g in c.label.evidence_groups for i in g.evidence_indices}}
    assert unused == {("V0-M-04", 1), ("V0-M-10", 2), ("V0-C-04", 0)}


def test_v0_accepts_crlf_questions(tmp_path):
    """Windows에서 받은 질문 파일은 줄바꿈만 다르다."""
    copy_v0(tmp_path)
    path = tmp_path / "v0_questions_50.json"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert len(load_v0(tmp_path).cases) == 50


@pytest.mark.parametrize("case", ["duplicate", "missing", "mode", "groups", "hash"])
def test_invalid_v0(tmp_path, case):
    labels = copy_v0(tmp_path)
    if case == "duplicate":
        labels.append(labels[0])
    elif case == "missing":
        labels.pop()
    elif case == "mode":
        labels[0]["retrieval"]["evaluation_mode"] = "multi_document"
    elif case == "groups":
        labels[0]["retrieval"]["evidence_groups"][0]["evidence_indices"] = [1]
    else:
        (tmp_path / "v0_questions_50.sha256").write_text("changed")
    (tmp_path / "v0_retrieval_labels.json").write_text(json.dumps(labels), encoding="utf-8")
    with pytest.raises(ValueError):
        load_v0(tmp_path)
