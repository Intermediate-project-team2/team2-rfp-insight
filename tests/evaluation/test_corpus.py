"""질문셋별 문서 범위(evaluation/corpus.py)를 검사한다."""

import json

import pytest

from evaluation.corpus import FULL_FILE, V0_DOC_IDS, V0_FILE, chunk_file
from evaluation.generation.files import QUESTION_SET_FILES
from src.config import PROJECT_ROOT


def write_full(data_dir, *doc_ids):
    path = data_dir / FULL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"doc_id": d, "text": "가\u2028나"}, ensure_ascii=False) for d in doc_ids]
    path.write_text("\n".join(lines), encoding="utf-8")
    return lines


def test_v0_keeps_only_its_documents_and_v1_uses_all(tmp_path):
    lines = write_full(tmp_path, "R001", "R002", "R013")
    path = chunk_file(tmp_path, "V0")
    assert path == tmp_path / V0_FILE
    assert path.read_text(encoding="utf-8") == f"{lines[0]}\n{lines[2]}\n"
    assert chunk_file(tmp_path, "V1") == tmp_path / FULL_FILE


def test_v0_file_follows_the_full_file(tmp_path):
    write_full(tmp_path, "R001")
    before = chunk_file(tmp_path, "V0").read_bytes()
    assert chunk_file(tmp_path, "V0").read_bytes() == before
    write_full(tmp_path, "R001", "R008")
    assert chunk_file(tmp_path, "V0").read_bytes() != before
    assert [p.name for p in (tmp_path / "processed").glob("*.tmp")] == []


def test_missing_full_file_and_no_v0_documents(tmp_path):
    assert chunk_file(tmp_path, "V0") == tmp_path / FULL_FILE
    write_full(tmp_path, "R002")
    with pytest.raises(ValueError, match="V0 문서"):
        chunk_file(tmp_path, "V0")


def test_v0_questions_only_need_v0_documents():
    questions = json.loads(PROJECT_ROOT.joinpath("data", *QUESTION_SET_FILES["V0"]).read_text(encoding="utf-8"))
    used = {e["doc_id"] for q in questions for e in q["evidence"]}
    used |= {d for q in questions if q["absence_check"] for d in q["absence_check"]["doc_ids"]}
    assert used == V0_DOC_IDS
