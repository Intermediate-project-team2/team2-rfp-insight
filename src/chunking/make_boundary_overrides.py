"""표 경계 검수 판정 파일 만들기: 규칙의 자동 판정과 근거 종합(글·그림·HWP 세 근거 중 2표 이상)이 다른 경계를 골라 boundary_overrides.csv 로 적는다.

- 대상: 근거 종합이 '이어짐' 또는 '새 표'로 정해졌고 자동 판정(덮어쓰기 적용 전 규칙의 판정)과 다른 경계
- 제외: 이유가 '머리 행 되풀이'이거나 다음 쪽 첫 행이 앞 표의 머리 행과 같은 경계(이으면 표 가운데에 머리 행이 끼어 들어간다. 쪽마다 머리 행이 있으므로 나눈 채 둔다)
- 이미 있는 판정은 이번 계산에 나오지 않아도 지우지 않는다(근거 자료가 없는 곳에서 다시 실행해도 같은 청크가 나오게 한다)
- 근거 종합이 정해지지 않은 경계는 덮어쓰지 않는다(규칙의 판정을 그대로 두고 chunk_boundary_pending.csv 에 남긴다)
- input_sha256 은 경계의 두 행(앞 표 마지막 행·다음 쪽 첫 행)의 해시다. 입력이 바뀌면 chunk_structure 가 이 판정을 무시하고 재검수 대상으로 적는다.
사용: python -I -X utf8 src/chunking/make_boundary_overrides.py <프로젝트 루트>  (chunk_boundary_review.csv, chunk_table_boundary_log.csv 가 먼저 있어야 한다)
"""
import csv
import sys
from pathlib import Path


def main(root: Path) -> int:
    ch = root / "chunks"
    need = [ch / "chunk_boundary_review.csv", ch / "chunk_table_boundary_log.csv"]
    if not all(p.exists() for p in need):
        print("검수 판정 파일을 만들지 않음: 앞 단계 결과가 없다 (처음 실행이면 한 번 더 돌린다)")
        return 0
    def rd(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    review, log = rd(need[0]), {(x["doc_id"], x["next_page"]): x for x in rd(need[1])}
    out = []
    for r in review:
        x = log.get((r["문서"], r["다음 쪽"]))
        want = {"이어짐": "join", "새 표": "split"}.get(r["근거 종합"])
        if not x or not want or want == x["auto"] or x.get("auto_reason", x["reason"]) == "머리 행 되풀이" or (want == "join" and r["머리 행 반복"] == "예"):
            continue
        out.append({"doc_id": r["문서"], "next_page": r["다음 쪽"], "decision": want, "input_sha256": x["input_sha256"],
                    "reason": f"근거 종합 {r['근거 종합']}(글 {r['글 읽기']}, 그림 {r['그림 읽기']}, HWP {r['HWP 대응']}); 규칙 판정 이유: {x.get("auto_reason", x["reason"])}"})
    old_file = ch / "boundary_overrides.csv"
    keep = []
    if old_file.exists():                      # 이미 확정한 판정은 근거가 이번에 없어도(예: HWP 원본이 없는 곳에서 다시 실행) 지우지 않는다. 입력이 바뀐 것은 chunk_structure 가 재검수 대상으로 적는다
        done = {(x["doc_id"], x["next_page"]) for x in out}
        keep = [x for x in rd(old_file) if (x["doc_id"], x["next_page"]) not in done]
    out = sorted(out + keep, key=lambda x: (x["doc_id"], int(x["next_page"])))
    with open(old_file, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["doc_id", "next_page", "decision", "input_sha256", "reason"])
        w.writeheader()
        w.writerows(out)
    print("경계 검수 판정", len(out), "건")
    return len(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
