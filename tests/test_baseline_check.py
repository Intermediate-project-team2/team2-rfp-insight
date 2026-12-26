"""기준 청크 기록(docs/chunking/baseline.json)과 그 검사(src/chunking/check_baseline.py)의 테스트.

실제 RFP 원문은 쓰지 않는다. 실제 기준 입력으로 재현까지 보려면 RFP_BASELINE_ROOT 에 데이터 폴더를 지정한다.
"""
import csv
import json
import os
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "chunking"))

import check_baseline as B  # noqa: E402
import chunk_common as C  # noqa: E402

META_HEADER = ["doc_id", "duplicate_doc_ids", "duplicate_file_names", "file_name", "agency", "project_name", "budget_krw"]


def write_metadata(root: Path, project_name: str = "시험사업", budget: str = "100") -> None:
    path = root / C.META
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(META_HEADER)
        w.writerow(["T001", "", "", "t.hwp", "시험기관", project_name, budget])


def write_pages(root: Path, text: str = "1. 개요\n\n이 사업은 시험용 문서를 다룬다.") -> None:
    path = root / C.INPUT
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"doc_id": "T001", "doc": "t.pdf", "page": 1, "text": text, "tables": [], "duplicate_of": None}
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def data_root(tmp_path):
    write_metadata(tmp_path)
    write_pages(tmp_path)
    return tmp_path


def lock_of(root: Path) -> dict:
    return {"method": "structure_v2", **B.measure(root)}


def test_lock_file_matches_baseline_config_and_shared_index():
    lock = B.read_lock()
    config = tomllib.loads((ROOT / "configs" / "01-baseline.toml").read_text(encoding="utf-8"))
    assert lock["method"] == config["chunking"]["method"]
    assert set(lock["inputs"]) == {C.INPUT, C.META, "docs/chunking/boundary_overrides.csv"}
    digest = lock["output"][B.OUTPUT]["sha256"]
    assert len(digest) == 64
    # 공유 색인의 이름 끝 24자가 청크 파일 해시의 앞 24자다
    assert digest[:24] in (ROOT / "docs" / "EXPERIMENT.md").read_text(encoding="utf-8")


def test_lock_records_the_override_file_in_the_repository():
    assert B.read_lock()["inputs"]["docs/chunking/boundary_overrides.csv"] == B.text_sha256(B.CS.OVERRIDE_FILE)


def test_text_sha256_ignores_line_ending_style(tmp_path):
    (tmp_path / "lf.csv").write_bytes(b"a,b\n1,2\n")
    (tmp_path / "crlf.csv").write_bytes(b"a,b\r\n1,2\r\n")
    assert B.text_sha256(tmp_path / "lf.csv") == B.text_sha256(tmp_path / "crlf.csv")


def test_metadata_digest_follows_only_the_columns_chunking_reads(tmp_path):
    write_metadata(tmp_path)
    base = B.metadata_digest(tmp_path / C.META)
    write_metadata(tmp_path, budget="999")
    assert B.metadata_digest(tmp_path / C.META) == base                  # 예산이 바뀌어도 청크는 그대로
    write_metadata(tmp_path, project_name="시험사업 ")
    assert B.metadata_digest(tmp_path / C.META) != base                  # 사업명은 빈칸 하나도 청크 머리에 들어간다


def test_check_passes_when_inputs_and_output_match_the_lock(data_root, tmp_path, capsys):
    lock_file = tmp_path / "lock.json"
    lock_file.write_text(json.dumps(lock_of(data_root), ensure_ascii=False), encoding="utf-8")
    assert B.main(data_root, lock_file) == 0
    assert "그대로 다시 만들어짐" in capsys.readouterr().out
    assert not (data_root / B.OUTPUT).exists()                           # 데이터 폴더에는 아무것도 쓰지 않는다


def test_check_fails_when_the_parsed_text_changes(data_root):
    lock = lock_of(data_root)
    write_pages(data_root, "1. 개요\n\n이 사업은 다른 문서를 다룬다.")
    rows = {name: same for name, _, _, same in B.check(data_root, lock)}
    assert rows[C.INPUT] is False and rows[B.OUTPUT] is False
    assert rows[C.META] is True


def test_check_fails_when_only_the_project_name_changes(data_root, tmp_path):
    lock_file = tmp_path / "lock.json"
    lock_file.write_text(json.dumps(lock_of(data_root), ensure_ascii=False), encoding="utf-8")
    write_metadata(data_root, project_name="[입찰공고] 시험사업")
    assert B.main(data_root, lock_file) == 1


def test_check_fails_when_the_recorded_output_differs(data_root):
    lock = lock_of(data_root)
    lock["output"][B.OUTPUT]["sha256"] = "0" * 64
    rows = {name: same for name, _, _, same in B.check(data_root, lock)}
    assert rows[B.OUTPUT] is False and rows[C.INPUT] is True


@pytest.mark.skipif(not os.environ.get("RFP_BASELINE_ROOT"), reason="기준 입력이 있는 데이터 폴더를 RFP_BASELINE_ROOT 로 지정할 때만 실행")
def test_real_baseline_is_reproduced():
    assert B.main(Path(os.environ["RFP_BASELINE_ROOT"])) == 0
