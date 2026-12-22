"""쪽 경계 표 검토표: 앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하는 일반 표 경계를 한 줄씩 적는다.

한 줄에는 문서·쪽·앞뒤 표 ID, 코드의 자동 판정(이었음/아니었음), 별도 읽기 두 가지(글 읽기·쪽 그림 읽기),
검토 필요 여부와 조치를 적는다. 읽기 결과는 사람이 한 것이 아니라 코드와 따로 한 별도 읽기이며, 정답이 아니다.
  - 글 읽기: 앞 표의 머리 행·끝 행과 다음 표의 첫 행(글)만 보고 판정
  - 그림 읽기: PDF 쪽 그림(앞 쪽 아래 + 다음 쪽 위)을 보고 판정
읽기 결과 파일(data/processed/chunk_boundary_reading_input.json)은 키가 '문서|쪽'이며, 없으면 읽기 칸은 '없음'으로 둔다.
사용: python -I -X utf8 src/chunking/review_table_boundaries.py <프로젝트 루트>
출력: data/processed/chunk_boundary_review.csv, data/processed/chunk_boundary_review.md (원문 인용 없음)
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
        units = CS.collect(pages, info["doc_id"])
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
            rows.append({"문서": info["doc_id"], "문서명": info["doc"], "앞 쪽": p - 1, "다음 쪽": p,
                         "앞 표 첫 행": pt[prev_lines[0][0]:prev_lines[0][1]], "앞 끝 행": [pt[a:b] for a, b in prev_lines[-2:]], "다음 첫 행": [nt[a:b] for a, b in next_lines[:3]],
                         "앞 표 ID": tid(pages[p - 1], pb, len(pb) - 1), "다음 표 ID": tid(page, blocks, 0),
                         "자동 판정": "이었음" if ua is not None and ua == ub else "아니었음"})
    return rows


ALIGN_THRESHOLD = 0.90          # 열 정렬 점수 기준(0~1). 31곳·523곳 표본에서는 이어짐 0.948~1.0, 새 표 0.738·0.986·0.998 이라 이 점수 하나로는 가르지 못한다


def classify_boundary(ev: dict, align_threshold: float = ALIGN_THRESHOLD) -> tuple[str, str]:
    """쪽 경계 한 곳을 복합 근거로 분류해 (MERGE | SEPARATE | REVIEW, 이유)를 돌려준다. 기록용이며 청크를 바꾸지 않는다.
    쓰임: 이 파일의 main 과 청킹은 부르지 않는다. 경계마다 근거를 모아 분류한 결과를 따로 기록할 때 쓰는 독립 함수이며 시험(tests/test_chunking_synthetic.py)에서만 실행된다.
    ev 키: adjacent(두 쪽이 이웃인가), new_section(새 절·새 표 제목), continues(행 번호·요구사항 번호 이어짐 또는 계속 표시),
           new_table(새 표 근거), cols_prev·cols_next(열 수, 모르면 None), align(열 정렬 점수 0~1 또는 None), header_repeat(머리 행 되풀이).
    규칙(위에서부터): 쪽이 이웃 아님·새 절 → SEPARATE / 이어짐·새 표 근거 충돌 → REVIEW / 열 수 다르거나 모름 → REVIEW /
    머리 행 되풀이뿐이고 다른 근거 없음 → REVIEW(병합·분리 모두 금지) / 정렬 ≥ 기준이고 이어짐 근거 → MERGE / 그 밖 → REVIEW."""
    if not isinstance(align_threshold, (int, float)) or isinstance(align_threshold, bool) or not 0 <= align_threshold <= 1:
        raise ValueError("align_threshold 는 0 이상 1 이하의 수여야 함")
    align = ev.get("align")
    if align is not None and not 0 <= align <= 1:
        raise ValueError("align 은 0 이상 1 이하여야 함")
    if not ev.get("adjacent"):
        return "SEPARATE", "두 쪽이 이웃이 아님"
    if ev.get("new_section"):
        return "SEPARATE", "새 절 또는 새 표 제목"
    cont, new = bool(ev.get("continues")), bool(ev.get("new_table"))
    if cont and new:
        return "REVIEW", "이어짐 근거와 새 표 근거가 충돌"
    cp, cn = ev.get("cols_prev"), ev.get("cols_next")
    if cp is None or cn is None:
        return "REVIEW", "열 수를 확인하지 못함"
    if cp != cn:
        return "REVIEW", "열 수가 다름"
    if ev.get("header_repeat") and not cont and not new:
        return "REVIEW", "머리 행 되풀이만으로는 합치지도 나누지도 않음"
    if cont and align is not None and align >= align_threshold:
        return "MERGE", "이어짐 근거와 열 정렬 점수가 기준 이상"
    return "REVIEW", "합칠 근거가 모자라거나 새 표 근거만 있음"


def classify(text: str, image: str) -> str:
    """두 읽기의 관계: 일치 / 충돌 / 한쪽·양쪽 판단 불가 / 읽기 없음."""
    valid = ("이어짐", "새 표")
    if "없음" in (text, image):
        return "읽기 없음"
    if text not in valid and image not in valid:
        return "양쪽 판단 불가"
    if text not in valid:
        return "글 판단 불가"
    if image not in valid:
        return "그림 판단 불가"
    return "판정 일치" if text == image else "판정 충돌"


def synthesize(votes: list) -> str:
    """글·그림·HWP 세 근거 중 '이어짐'/'새 표'만 세어, 한쪽이 2표 이상이고 다른 쪽보다 많을 때만 정한다."""
    c, n = votes.count("이어짐"), votes.count("새 표")
    if c >= 2 and c > n:
        return "이어짐"
    if n >= 2 and n > c:
        return "새 표"
    return "미정"


def group_logical_tables(rows: list[dict]) -> list[dict]:
    """자동으로 이었거나 근거 종합이 '이어짐'인 경계를 쪽 순서대로 이어 한 묶음(논리 표)으로 만든다(청크에는 쓰지 않는 기록).
    묶음이 이어지려면 같은 문서이고 쪽이 맞물리며(앞 경계의 다음 쪽 = 이 경계의 앞 쪽), 앞 경계의 '다음 표 ID'가 이 경계의 '앞 표 ID'와 같은 표여야 한다."""
    groups, cur = [], None
    for r in sorted(rows, key=lambda r: (r["문서"], r["다음 쪽"])):
        link = r["자동 판정"] == "이었음" or r["근거 종합"] == "이어짐"
        if not link:
            cur = None
            continue
        kind = "확정(자동 이음과 근거 종합이 모두 이어짐)" if r["자동 판정"] == "이었음" and r["근거 종합"] == "이어짐" else \
               "후보(자동 이음만, 근거 종합은 미정)" if r["자동 판정"] == "이었음" and r["근거 종합"] == "미정" else \
               "후보(근거 종합이 이어짐이지만 자동으로는 잇지 않음: 머리 행 반복 등)" if r["자동 판정"] != "이었음" else "충돌(자동 이음인데 근거 종합은 새 표)"
        # 같은 묶음이 되려면 같은 문서이고, 앞 경계의 '다음 표'가 이 경계의 '앞 표'와 같은 표여야 한다(쪽 번호만 맞는 다른 표는 잇지 않는다)
        chained = bool(cur) and cur["문서"] == r["문서"] and cur["끝 쪽"] == r["앞 쪽"] and bool(cur["표 ID"][-1]) and cur["표 ID"][-1] == r["앞 표 ID"]
        if chained:
            cur["끝 쪽"] = r["다음 쪽"]
            cur["경계 수"] += 1
            cur["표 ID"] += [r["다음 표 ID"]]
            cur["근거"].append(kind)
        else:
            cur = {"문서": r["문서"], "시작 쪽": r["앞 쪽"], "끝 쪽": r["다음 쪽"], "경계 수": 1, "표 ID": [r["앞 표 ID"], r["다음 표 ID"]], "근거": [kind]}
            groups.append(cur)
    per_doc = Counter()
    for g in groups:
        per_doc[g["문서"]] += 1
        g["논리 표 ID"] = f"{g['문서']}_LT{per_doc[g['문서']]:03d}"
        g["연결 근거"] = " / ".join(f"{k} {v}" for k, v in Counter(g.pop("근거")).items())
        g["표 ID"] = ";".join(t for t in g["표 ID"] if t)
    return groups


def main(root: Path) -> dict:
    import match_hwp_tables as MH
    reads = {}
    src = root / "data" / "processed" / "chunk_boundary_reading_input.json"
    if src.exists():
        reads = json.loads(src.read_text(encoding="utf-8"))
    rows = boundaries(root)
    log = {}
    logf = root / "data" / "processed" / "chunk_table_boundary_log.csv"
    if logf.exists():
        with open(logf, encoding="utf-8-sig", newline="") as f:
            log = {(x["doc_id"], int(x["next_page"])): x for x in csv.DictReader(f)}
    for r in rows:                      # 자동 판정 = 검수 덮어쓰기를 적용하기 전 규칙의 판정, 최종 판정 = 실제로 청킹에 쓴 판정
        x = log.get((r["문서"], r["다음 쪽"]), {})
        r["판정 이유"], r["판정 출처"] = x.get("reason", "기록 없음"), x.get("source", "기록 없음")
        r["최종 판정"] = r["자동 판정"]
        if x:
            r["자동 판정"] = "이었음" if x["auto"] == "join" else "아니었음"
    hwp = MH.judge(root, rows)
    names = {"continue": "이어짐", "new": "새 표", "unsure": "판단 불가"}
    kinds, rel, rep = Counter(), Counter(), Counter()
    for r in rows:
        rd = reads.get(f"{r['문서']}|{r['다음 쪽']}", {})
        r["글 읽기"], r["그림 읽기"] = names.get(rd.get("글"), "없음"), names.get(rd.get("그림"), "없음")
        r["HWP 대응"] = hwp.get(f"{r['문서']}|{r['다음 쪽']}", "없음")
        r["두 읽기 관계"] = classify(r["글 읽기"], r["그림 읽기"])
        r["근거 종합"] = synthesize([r["글 읽기"], r["그림 읽기"], r["HWP 대응"]])
        sq = lambda t: "".join(t.split())
        r["머리 행 반복"] = "예" if sq(r["앞 표 첫 행"]) == sq(r["다음 첫 행"][0]) else "아니오"
        auto = r["자동 판정"] == "이었음"
        if r["근거 종합"] == "미정":
            r["검토 필요"], r["조치"] = "예(근거 종합이 정해지지 않음)", "유지(판단 불가로 남김)"
        elif auto != (r["근거 종합"] == "이어짐"):
            r["검토 필요"], r["조치"] = "예(자동 판정과 근거 종합이 다름)", "사례 목록"
        else:
            r["검토 필요"], r["조치"] = "아니오", "유지"
        kinds[(r["자동 판정"], r["근거 종합"])] += 1
        rep[(r["자동 판정"], r["근거 종합"], r["머리 행 반복"])] += 1
        rel[r["두 읽기 관계"]] += 1
    pending = [r for r in rows if r["검토 필요"].startswith("예") and not (r["자동 판정"] != "이었음" and r["머리 행 반복"] == "예")]
    with open(root / "data" / "processed" / "chunk_boundary_pending.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["문서", "앞 쪽", "다음 쪽", "자동 판정", "판정 이유", "글 읽기", "그림 읽기", "HWP 대응", "근거 종합", "머리 행 반복", "검토 필요"], extrasaction="ignore")
        w.writeheader()
        w.writerows(pending)
    out = root / "data" / "processed" / "chunk_boundary_review.csv"
    cols = ["문서", "앞 쪽", "다음 쪽", "앞 표 ID", "다음 표 ID", "자동 판정", "최종 판정", "판정 이유", "판정 출처", "글 읽기", "그림 읽기", "두 읽기 관계", "HWP 대응", "근거 종합", "머리 행 반복", "검토 필요", "조치"]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    groups = group_logical_tables(rows)
    with open(root / "data" / "processed" / "chunk_logical_tables.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["논리 표 ID", "문서", "시작 쪽", "끝 쪽", "경계 수", "표 ID", "연결 근거"])
        w.writeheader()
        w.writerows(groups)
    n = len(rows)
    auto_join = sum(r["자동 판정"] == "이었음" for r in rows)
    hw = Counter(r["HWP 대응"] for r in rows)
    lines = ["# 청킹 쪽 경계 검토표", "",
             "앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하며 칸 수가 같고 요구사항 번호가 없는 일반 표 경계를 한 줄씩 적은 것입니다(`chunk_boundary_review.csv`).",
             "근거는 셋입니다. 글 읽기(표의 글만 보고 판정), 그림 읽기(PDF 쪽 그림을 보고 판정), HWP 대응(`match_hwp_tables.py`: HWP 원본 표의 행과 글로 맞춤). 모두 청킹 규칙과 따로 만든 것이지만 정답은 아닙니다. 글·그림·HWP 중 '이어짐'과 '새 표'만 세어 한쪽이 2표 이상이고 더 많을 때만 근거 종합으로 정합니다.", "",
             "| 항목 | 수 |", "|---|---|", f"| 경계(전체) | {n} |", f"| 자동으로 이은 곳 | {auto_join} |", f"| 자동으로 잇지 않은 곳 | {n - auto_join} |", "",
             "두 읽기(글·그림)의 관계", "", "| 관계 | 수 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rel.most_common()] + [
             "", "HWP 대응 결과", "", "| 결과 | 수 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in hw.most_common()] + [
             "", "자동 판정과 근거 종합", "", "| 자동 판정 | 근거 종합 | 수 |", "|---|---|---|"] + [f"| {a} | {b} | {v} |" for (a, b), v in sorted(kinds.items())] + [
             "", f"이은 곳 중 근거 종합이 '새 표'인 곳(오연결 후보)은 {kinds[('이었음', '새 표')]}곳, '이어짐'인 곳은 {kinds[('이었음', '이어짐')]}곳, 정해지지 않은 곳은 {kinds[('이었음', '미정')]}곳입니다. 잇지 않은 곳 중 근거 종합이 '이어짐'인 곳은 {kinds[('아니었음', '이어짐')]}곳이며, 대부분은 다음 쪽에서 앞 표의 머리 행이 되풀이되는 표입니다(쪽마다 머리 행이 있어 청크에는 문제가 없고 별도 표 단위로 나뉩니다).",
             f"잇지 않은 곳 중 근거 종합이 '이어짐'인 {kinds[('아니었음', '이어짐')]}곳을 나누면, 다음 쪽에서 머리 행이 되풀이되는 곳이 {rep[('아니었음', '이어짐', '예')]}곳, 되풀이되지 않는데 이어짐으로 종합된 곳(놓친 이음 후보)이 {rep[('아니었음', '이어짐', '아니오')]}곳입니다.",
             "HWP 대응은 같은 글이 여러 표에 있거나 글이 서로 다르게 변환된 표에서는 정해지지 않으며(대응 실패·모호), HWP 원본이 없는 문서는 'HWP 없음'입니다."]
    (root / "data" / "processed" / "chunk_boundary_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = {"경계": n, "자동으로 이은 곳": auto_join, "오연결 후보": kinds[("이었음", "새 표")], "미연결 후보": kinds[("아니었음", "이어짐")], "머리 행 반복 없는 미연결 후보": rep[("아니었음", "이어짐", "아니오")],
           "논리 표 묶음": len(groups), "검수 대기 경계": len(pending), "근거 종합 미정": sum(v for (a, b), v in kinds.items() if b == "미정"), "두 읽기 충돌": rel["판정 충돌"]}
    print(res)
    return res


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
