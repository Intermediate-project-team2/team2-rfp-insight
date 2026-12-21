"""실행 기록: 입력·코드·결과 파일의 SHA-256 과 핵심 수치를 한 파일(data/processed/chunk_manifest.json)에 남기고,
보고서·노트북·검증 문서의 청크 수가 검사 결과 JSON 과 같은지 대조한다. 어긋나면 경고를 돌려준다.

사용: python -I -X utf8 src/chunking/build_manifest.py <프로젝트 루트>  (run_chunking.py 가 마지막에 부른다)
"""
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(root: Path) -> list:
    chunks = root / "data" / "processed"
    check = json.loads((chunks / "chunk_check.json").read_text(encoding="utf-8"))
    names = list(check)
    base, stru = check[names[0]], check["구조 기반"]
    inputs = {n: sha(root / n) for n in ("파싱_최종본/rfp_parsed_final.jsonl", "공유자료/최종/메타데이터_98건.csv") if (root / n).exists()}
    code = {p.name: sha(p) for p in sorted(HERE.glob("*.py"))}
    outputs = {p.name: sha(p) for p in sorted(chunks.iterdir()) if p.is_file() and p.name != "chunk_manifest.json"}
    manifest = {"만든 때": time.strftime("%Y-%m-%d %H:%M:%S"), "입력 해시": inputs, "코드 해시": code, "결과 해시": outputs,
                "핵심 수치": {"기준 청크": base["청크"], "구조 기반 청크": stru["청크"], "본문 200자 미만(구조 기반)": stru["본문 200자 미만 청크"],
                            "누락 글자(구조 기반)": stru["누락 글자"], "원문과 다른 청크(구조 기반)": stru["원문과 다른 청크"]}}
    (chunks / "chunk_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    # 문서의 청크 수가 검사 결과와 같은지 (파일이 있는 것만)
    warn = []
    want = {"구조 기반 청크": f"{stru['청크']:,}", "기준 청크": f"{base['청크']:,}", "본문 200자 미만": f"{stru['본문 200자 미만 청크']:,}"}
    for rel in ("RFP_파싱_검증_보고서.md", "data/processed/chunk_validation.md", "data/processed/README.md"):
        f = root / rel
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        for label in ("구조 기반 청크", "기준 청크"):
            if want[label] not in text and f"{stru['청크'] if label.startswith('구조') else base['청크']}" not in text:
                warn.append(f"{rel}: {label} 수 {want[label]} 가 문서에 없음")
    nb = root / "notebooks" / "pipeline" / "pipeline_end_to_end.ipynb"
    if nb.exists() and want["구조 기반 청크"] not in nb.read_text(encoding="utf-8"):
        warn.append(f"pipeline_end_to_end.ipynb: 구조 기반 청크 수 {want['구조 기반 청크']} 가 노트북에 없음")
    for w in warn:
        print("경고:", w)
    return warn


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
