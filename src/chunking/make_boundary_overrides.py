"""표 경계 검수 판정 파일 만들기: 규칙의 자동 판정과 근거 종합(글·그림·HWP 세 근거 중 2표 이상)이 다른 경계를 골라 boundary_overrides.csv 로 적는다.

- 대상: 근거 종합이 '이어짐' 또는 '새 표'로 정해졌고 자동 판정(덮어쓰기 적용 전 규칙의 판정)과 다른 경계
- 제외: 이유가 '머리 행 되풀이'이거나 다음 쪽 첫 행이 앞 표의 머리 행과 같은 경계(이으면 표 가운데에 머리 행이 끼어 들어간다. 쪽마다 머리 행이 있으므로 나눈 채 둔다)
- 이미 있는 판정은 이번 계산에 나오지 않아도 지우지 않는다(근거 자료가 없는 곳에서 다시 실행해도 같은 청크가 나오게 한다)
- 근거 종합이 정해지지 않은 경계는 덮어쓰지 않는다(규칙의 판정을 그대로 두고 chunk_boundary_pending.csv 에 남긴다)
- input_sha256 은 경계의 두 행(앞 표 마지막 행·다음 쪽 첫 행)의 해시다. 입력이 바뀌면 chunk_structure 가 이 판정을 무시하고 재검수 대상으로 적는다.
사용: python -I -X utf8 src/chunking/make_boundary_overrides.py <프로젝트 루트>  (chunk_boundary_review.csv, chunk_table_boundary_log.csv 가 먼저 있어야 한다)
- 앞 단계 결과가 없으면 BLOCKED 메시지를 내고 main 은 None 을 돌려주며, 단독 실행은 종료 코드 2 로 끝난다(성공 0 과 구분).
  run_chunking 은 처음 실행하는 폴더에서 이 결과가 아직 없는 것이 정상이라 None 을 오류로 보지 않고 기존 판정 파일을 그대로 쓴다.
- 같은 경계 키(문서, 다음 쪽)가 근거 파일이나 기존 판정 파일에 두 번 나오면 ValueError 로 멈춘다.
"""
import csv
import sys
from collections import Counter
from pathlib import Path


BASE_FILE = Path(__file__).resolve().parents[2] / "docs" / "chunking" / "boundary_overrides.csv"


def main(root: Path, base: Path | None = None):
    """반환: 판정 건수(int). 앞 단계 결과가 없으면 None(BLOCKED)."""
    ch = root / "data" / "processed"
    need = [ch / "chunk_boundary_review.csv", ch / "chunk_table_boundary_log.csv"]
    if not all(p.exists() for p in need):
        print("BLOCKED: 검수 판정 파일을 만들지 않음. 앞 단계 결과가 없다: " + ", ".join(p.name for p in need if not p.exists()) + " (처음 실행이면 청킹을 한 번 더 돌린다)")
        return None
    def rd(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    review, log_rows = rd(need[0]), rd(need[1])
    dup = sorted(k for k, n in Counter((x["doc_id"], x["next_page"]) for x in log_rows).items() if n > 1)
    dup += sorted(k for k, n in Counter((x["문서"], x["다음 쪽"]) for x in review).items() if n > 1)
    if dup:
        raise ValueError(f"경계 키(문서, 다음 쪽)가 중복됨: {dup[:5]}{' …' if len(dup) > 5 else ''} ({len(dup)}건)")
    log = {(x["doc_id"], x["next_page"]): x for x in log_rows}
    out_file = ch / "boundary_overrides.csv"                 # 데이터 폴더의 기록용 사본
    old_file = Path(base) if base else BASE_FILE             # 기준 판정 파일(저장소 docs/chunking)
    manual = set()                              # 쪽 그림을 직접 보고 정한 판정(source 가 '쪽 그림'으로 시작)은 근거 종합이 달라도 덮어쓰지 않는다
    if old_file.exists():
        olds = Counter((x["doc_id"], x["next_page"]) for x in rd(old_file))
        if any(n > 1 for n in olds.values()):
            raise ValueError(f"기존 boundary_overrides.csv 에 경계 키 중복 {sum(n > 1 for n in olds.values())}건")
        manual = {(x["doc_id"], x["next_page"]) for x in rd(old_file) if (x.get("source") or "").startswith("쪽 그림")}
    out = []
    for r in review:
        x = log.get((r["문서"], r["다음 쪽"]))
        want = {"이어짐": "join", "새 표": "split"}.get(r["근거 종합"])
        if (r["문서"], r["다음 쪽"]) in manual:
            continue
        if not x or not want or want == x["auto"] or x.get("auto_reason", x["reason"]) == "머리 행 되풀이" or (want == "join" and r["머리 행 반복"] == "예"):
            continue
        out.append({"doc_id": r["문서"], "next_page": r["다음 쪽"], "decision": want, "input_sha256": x["input_sha256"],
                    "reason": f"근거 종합 {r['근거 종합']}(글 {r['글 읽기']}, 그림 {r['그림 읽기']}, HWP {r['HWP 대응']}); 규칙 판정 이유: {x.get("auto_reason", x["reason"])}",
                    "source": "근거 종합(글·그림·HWP 3근거 중 2표 이상)"})
    keep = []
    if old_file.exists():                      # 이미 확정한 판정은 근거가 이번에 없어도(예: HWP 원본이 없는 곳에서 다시 실행) 지우지 않는다. 입력이 바뀐 것은 chunk_structure 가 재검수 대상으로 적는다
        done = {(x["doc_id"], x["next_page"]) for x in out}
        keep = [x for x in rd(old_file) if (x["doc_id"], x["next_page"]) not in done]
        for x in keep:
            x.setdefault("source", "")
    out = sorted(out + keep, key=lambda x: (x["doc_id"], int(x["next_page"])))
    if not out:
        print("경계 검수 판정 0건: 근거가 없어 파일을 쓰지 않음")
        return 0
    key = lambda rows: {(x["doc_id"], x["next_page"], x["decision"]) for x in rows}
    added = key(out) - key(rd(old_file) if old_file.exists() else [])
    if added:
        print(f"주의: 기준 판정 파일에 없는 판정 {len(added)}건. 청킹에 쓰려면 docs/chunking/boundary_overrides.csv 에 반영해야 한다")
    with open(out_file, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["doc_id", "next_page", "decision", "input_sha256", "reason", "source"])
        w.writeheader()
        w.writerows(out)
    print("경계 검수 판정", len(out), "건")
    return len(out)


if __name__ == "__main__":
    sys.exit(2 if main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()) is None else 0)
