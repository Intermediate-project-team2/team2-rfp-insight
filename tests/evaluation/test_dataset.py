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


@pytest.fixture
def v0_rows():
    return json.loads((config.PROJECT_ROOT / "data/evaluation/v0/v0_questions_50.json").read_bytes())


def write_v0(directory, rows):
    (directory / "v0_questions_50.json").write_text(json.dumps(rows), encoding="utf-8")


def test_v0_labels_come_from_its_own_evidence(tmp_path, v0_rows):
    write_v0(tmp_path, v0_rows)
    dataset = load_v0(tmp_path)
    assert [c.qid for c in dataset.cases] == [row["qid"] for row in v0_rows]
    assert len(dataset.baseline) == 30
    for case, row in zip(dataset.cases, v0_rows, strict=True):
        # 인용 하나가 필수 근거 그룹 하나다
        assert [g.evidence_indices for g in case.label.evidence_groups] == [[i] for i in range(len(row["evidence"]))]
        assert case.label.relevant_doc_ids == list(dict.fromkeys(e["doc_id"] for e in row["evidence"]))
        assert case.pdf_quotes and not case.search.filters


@pytest.mark.parametrize("case", ["duplicate", "missing", "category", "no_evidence"])
def test_invalid_v0(tmp_path, v0_rows, case):
    if case == "duplicate":
        v0_rows.append(v0_rows[0])
    elif case == "missing":
        v0_rows.pop()
    elif case == "category":
        v0_rows[0]["category"] = "follow_up"
    else:
        v0_rows[0]["evidence"] = []
    write_v0(tmp_path, v0_rows)
    with pytest.raises(ValueError):
        load_v0(tmp_path)
