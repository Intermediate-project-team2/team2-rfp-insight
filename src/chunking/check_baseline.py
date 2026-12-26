"""기준 청크가 그대로 다시 만들어지는지 확인한다.

기준 = 공유 색인이 쓰는 structure_chunks.jsonl. 입력과 출력의 해시는 docs/chunking/baseline.json 에 적혀 있다.
기록에는 데이터 폴더 안의 경로를 적지 않고 항목 이름만 적는다. 경로는 chunk_common 의 INPUT, META 가 정한다.
입력 3개(파싱 최종본, 메타데이터에서 청킹이 읽는 열, 검수 판정 파일)를 기록과 견주고,
임시 폴더에서 청킹을 돌려 나온 청크 파일을 기록과 견준다. 데이터 폴더의 청크 파일은 건드리지 않는다.

사용: python -I -X utf8 src/chunking/check_baseline.py <데이터 폴더>
종료 코드: 모두 같으면 0, 하나라도 다르면 1
"""
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402

LOCK = Path(__file__).resolve().parents[2] / "docs" / "chunking" / "baseline.json"
META_COLUMNS = ("doc_id", "file_name", "agency", "project_name", "duplicate_file_names")     # chunk_common.load 가 읽는 열
OUTPUT = "data/processed/structure_chunks.jsonl"                                              # 청킹이 쓰는 곳(데이터 폴더 기준)
# 기록(baseline.json)의 항목 이름과, 그 값을 재는 파일
PAGES, METADATA, OVERRIDES, CHUNKS = "parsed_pages", "metadata_columns", "boundary_overrides", "structure_chunks"
FILES = {PAGES: C.INPUT, METADATA: C.META, OVERRIDES: "docs/chunking/boundary_overrides.csv", CHUNKS: OUTPUT}


def file_sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def text_sha256(path: Path) -> str:
    """줄바꿈을 LF 로 맞춘 글의 해시. 저장소 파일은 내려받는 컴퓨터에 따라 줄바꿈이 달라질 수 있다."""
    text = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(text).hexdigest()


def metadata_digest(path: Path) -> str:
    """메타데이터에서 청킹이 읽는 열만의 해시. 예산·기간 같은 다른 열이 바뀌어도 청크는 그대로이므로 넣지 않는다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = sorted([r[c] for c in META_COLUMNS] for r in csv.DictReader(f))
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


def read_lock(path: Path = LOCK) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def rebuild(root: Path, work: Path) -> Path:
    """입력 두 파일을 work 로 복사해 거기서 청킹한다. 판정 파일은 저장소의 것(docs/chunking)을 쓴다."""
    for name in (C.INPUT, C.META):
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, work / name)
    return CS.main(work)


def measure(root: Path) -> dict:
    """지금 입력과, 그 입력으로 다시 만든 청크의 값. 기록(baseline.json)과 같은 모양이다."""
    with tempfile.TemporaryDirectory() as tmp:
        out = rebuild(root, Path(tmp))
        with open(out, "rb") as f:
            chunks = sum(1 for _ in f)
        produced = {"sha256": file_sha256(out), "chunks": chunks}
    return {
        "inputs": {
            PAGES: file_sha256(root / C.INPUT),
            METADATA: metadata_digest(root / C.META),
            OVERRIDES: text_sha256(CS.OVERRIDE_FILE),
        },
        "output": {CHUNKS: produced},
    }


def check(root: Path, lock: dict) -> list[tuple[str, str, str, bool]]:
    """[(항목, 기록한 값, 지금 값, 같은가)]"""
    now = measure(root)
    rows = [(name, want, now["inputs"][name], want == now["inputs"][name]) for name, want in lock["inputs"].items()]
    want, got = lock["output"][CHUNKS], now["output"][CHUNKS]
    rows.append((CHUNKS, want["sha256"], got["sha256"], want["sha256"] == got["sha256"]))
    rows.append(("청크 수", str(want["chunks"]), str(got["chunks"]), want["chunks"] == got["chunks"]))
    return rows


def main(root: Path, lock_file: Path = LOCK) -> int:
    rows = check(root, read_lock(lock_file))
    print()
    for name, want, got, same in rows:
        print(f"{'같음' if same else '다름'}  {name}" + (f" ({FILES[name]})" if name in FILES else ""))
        if not same:
            print(f"      기록 {want[:24]}\n      지금 {got[:24]}")
    bad = [name for name, _, _, same in rows if not same]
    print("기준 청크가 그대로 다시 만들어짐" if not bad else f"기준과 다른 항목 {len(bad)}개: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
