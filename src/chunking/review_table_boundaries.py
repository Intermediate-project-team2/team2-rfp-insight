"""쪽 경계 표 검토표: 앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하는 일반 표 경계를 한 줄씩 적는다.

한 줄에는 문서·쪽·앞뒤 표 ID, 코드의 자동 판정(이었음/아니었음), 별도 읽기 두 가지(글 읽기·쪽 그림 읽기),
검토 필요 여부와 조치를 적는다. 읽기 결과는 사람이 한 것이 아니라 코드와 따로 한 별도 읽기이며, 정답이 아니다.
  - 글 읽기: 앞 표의 머리 행·끝 행과 다음 표의 첫 행(글)만 보고 판정
  - 그림 읽기: PDF 쪽 그림(앞 쪽 아래 + 다음 쪽 위)을 보고 판정
읽기 결과 파일(chunks/청킹_경계읽기_입력.json)은 키가 '문서|쪽'이며, 없으면 읽기 칸은 '없음'으로 둔다.
사용: python -I -X utf8 src/chunking/review_table_boundaries.py <프로젝트 루트>
출력: chunks/청킹_경계검토표.csv, chunks/청킹_경계검토.md (원문 인용 없음)
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402


def boundaries(root: Path) -> list[dict]:
    rows = []
    for info, pages in C.load(root):
        units = CS.collect(pages)
        where = {}
        for ui, u in enumerate(units):
            for p, s, e, _ in u["rows"]:
                where[(p, s)] = ui
        for p, page in pages.items():
            blocks = C.blocks_of(page["text"])
            if not blocks or blocks[0][0] != "table" or p - 1 not in pages:
                continue
            pb = C.blocks_of(pages[p - 1]["text"])
            if not pb or pb[-1][0] != "table":
                continue
            prev_lines, next_lines = pb[-1][1], blocks[0][1]
            pt, nt = pages[p - 1]["text"], page["text"]
            last, first = pt[prev_lines[-1][0]:prev_lines[-1][1]], nt[next_lines[0][0]:next_lines[0][1]]
            if last.count("|") != first.count("|") or any(CS.codes_in(nt[s:e]) for s, e in next_lines):
                continue
            ua, ub = where.get((p - 1, prev_lines[-1][0])), where.get((p, next_lines[0][0]))
            if ua is not None and units[ua]["type"] == "requirement":
                continue

            def tid(pg, bl, want):
                for tid_, best, _, _ in C.table_links(pg, bl):
                    if best == want:
                        return tid_
                return ""
            rows.append({"문서": info["doc_id"], "앞 쪽": p - 1, "다음 쪽": p,
                         "앞 표 ID": tid(pages[p - 1], pb, len(pb) - 1), "다음 표 ID": tid(page, blocks, 0),
                         "자동 판정": "이었음" if ua is not None and ua == ub else "아니었음"})
    return rows


def main(root: Path) -> dict:
    reads = {}
    src = root / "chunks" / "청킹_경계읽기_입력.json"
    if src.exists():
        reads = json.loads(src.read_text(encoding="utf-8"))
    rows = boundaries(root)
    names = {"continue": "이어짐", "new": "새 표", "unsure": "판단 불가"}
    kinds = Counter()
    for r in rows:
        rd = reads.get(f"{r['문서']}|{r['다음 쪽']}", {})
        r["글 읽기"], r["그림 읽기"] = names.get(rd.get("글"), "없음"), names.get(rd.get("그림"), "없음")
        both = (r["글 읽기"], r["그림 읽기"])
        if r["글 읽기"] == r["그림 읽기"] and r["글 읽기"] in ("이어짐", "새 표"):
            consensus = r["글 읽기"]
        else:
            consensus = "갈림"
        r["두 읽기"] = consensus
        if consensus == "갈림":
            r["검토 필요"] = "예(두 읽기가 갈림)"
            r["조치"] = "유지(판단 불가로 남김)"
        elif (r["자동 판정"] == "이었음") != (consensus == "이어짐"):
            r["검토 필요"] = "예(자동 판정과 두 읽기가 다름)"
            r["조치"] = "사례 목록(규칙으로 못 줄임)"
        else:
            r["검토 필요"] = "아니오"
            r["조치"] = "유지"
        kinds[(r["자동 판정"], consensus)] += 1
    out = root / "chunks" / "청킹_경계검토표.csv"
    cols = ["문서", "앞 쪽", "다음 쪽", "앞 표 ID", "다음 표 ID", "자동 판정", "글 읽기", "그림 읽기", "두 읽기", "검토 필요", "조치"]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    n = len(rows)
    auto_join = sum(r["자동 판정"] == "이었음" for r in rows)
    wrong_join = kinds[("이었음", "새 표")]
    missed = kinds[("아니었음", "이어짐")]
    lines = ["# 청킹 쪽 경계 검토표", "",
             "앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하며 칸 수가 같고 요구사항 번호가 없는 일반 표 경계를 한 줄씩 적은 것입니다(`청킹_경계검토표.csv`).",
             "읽기 결과는 사람이 한 검수가 아니라 코드와 따로 한 별도 읽기이고 정답이 아닙니다. 두 읽기가 같을 때만 '이어짐' 또는 '새 표'로 보고, 갈리면 '판단 불가'로 남깁니다.", "",
             "| 항목 | 수 |", "|---|---|", f"| 경계(전체) | {n} |", f"| 자동으로 이은 곳 | {auto_join} |", f"| 자동으로 잇지 않은 곳 | {n - auto_join} |",
             f"| 두 읽기가 같은 곳(이어짐/새 표) | {kinds[('이었음', '이어짐')] + kinds[('이었음', '새 표')] + kinds[('아니었음', '이어짐')] + kinds[('아니었음', '새 표')]} |",
             f"| 두 읽기가 갈려 판단 불가로 남긴 곳 | {kinds[('이었음', '갈림')] + kinds[('아니었음', '갈림')]} |",
             f"| 이은 곳 중 두 읽기가 모두 새 표(오연결 후보) | {wrong_join} |",
             f"| 이은 곳 중 두 읽기가 모두 이어짐 | {kinds[('이었음', '이어짐')]} |",
             f"| 이은 곳 중 판단 불가 | {kinds[('이었음', '갈림')]} |",
             f"| 잇지 않은 곳 중 두 읽기가 모두 이어짐(미연결 후보) | {missed} |",
             f"| 잇지 않은 곳 중 두 읽기가 모두 새 표 | {kinds[('아니었음', '새 표')]} |",
             f"| 잇지 않은 곳 중 판단 불가 | {kinds[('아니었음', '갈림')]} |", "",
             "잇지 않은 곳 중 '이어짐'인 대부분은 다음 쪽에서 앞 표의 머리 행이 되풀이되는 표입니다. 쪽마다 머리 행이 있어 청크에는 문제가 없고, 별도 표 단위로 나뉘는 것이 표 단위 지표에 반영됩니다.",
             "검토 필요 행은 CSV의 '검토 필요' 칸으로 걸러 볼 수 있고, 조치는 '유지' 또는 '사례 목록'입니다(규칙으로 줄이지 못한 곳은 줄였다고 적지 않습니다)."]
    (root / "chunks" / "청킹_경계검토.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = {"경계": n, "자동으로 이은 곳": auto_join, "오연결 후보": wrong_join, "미연결 후보": missed,
           "판단 불가": kinds[("이었음", "갈림")] + kinds[("아니었음", "갈림")]}
    print(res)
    return res


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
