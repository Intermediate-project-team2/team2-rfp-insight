"""입력 데이터 탐색(EDA): 파싱 최종본을 청킹하기 전에 길이·표·요구사항·제목이 어떻게 분포하는지 센다.

노트북 02장과 그 해석 글의 수치가 모두 이 파일의 `explore()`에서 나온다(같은 함수를 노트북과 문서 만들기가 함께 쓴다).
원문은 출력하지 않고 개수·길이만 돌려준다.
사용: python -I -X utf8 src/chunking/explore_input.py <프로젝트 루트>   → data/processed/chunk_input_exploration.json
"""
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q / 100 * len(xs)))] if xs else 0


def summary(xs) -> dict:
    return {"개수": len(xs), "최소": min(xs), "평균": round(statistics.mean(xs), 1), "중앙값": statistics.median(xs),
            "P90": pct(xs, 90), "P99": pct(xs, 99), "최대": max(xs)}


def explore(root: Path) -> dict:
    docs = C.load(root)
    rec, pages_per, chars_per, page_chars, empty, para, tbl_chars, tbl_rows = {}, {}, {}, [], [], [], [], []
    tbl_ratio, req_len, req_codes, heads, tbl_per_page = {}, [], Counter(), Counter(), []
    html_tables = 0
    has_req = {}
    first = None
    for info, pages in docs:
        d = info["doc_id"]
        pages_per[d] = len(pages)
        chars_per[d] = sum(len(p["text"]) for p in pages.values())
        t_chars = 0
        for n, p in pages.items():
            first = first or p
            text = p["text"]
            page_chars.append(len(text))
            if not text.strip():
                empty.append((d, n))
            html_tables += len(p["tables"])
            blocks = C.blocks_of(text)
            tcount = 0
            for kind, lines in blocks:
                s, e = lines[0][0], lines[-1][1]
                if kind == "table":
                    tcount += 1
                    tbl_chars.append(e - s)
                    tbl_rows.append(len(lines))
                    t_chars += e - s
                else:
                    para.append(e - s)
                    head = text[s:lines[0][1]].strip()
                    if len(head) < 50 and "…" not in head:
                        if CS.ROMAN.match(head) or CS.LATIN.match(head):
                            heads["큰 제목(로마 숫자·장)"] += 1
                        elif CS.NUM.match(head) or (len(head) < 30 and CS.NUM_NODOT.match(head) and not CS.NOT_TITLE.match(head)):
                            heads["작은 제목(번호)"] += 1
            tbl_per_page.append(tcount)
        tbl_ratio[d] = t_chars / max(chars_per[d], 1)
        units = CS.collect(pages, info["doc_id"])
        has_req[d] = any(u["type"] == "requirement" for u in units)
        for u in units:
            if u["type"] == "requirement":
                req_len.append(sum(e - s + 1 for _, s, e, _ in u["rows"]))
                for c in u["codes"]:
                    req_codes[re.sub(r"[\d]+$", "", c)] += 1
    with open(root / C.INPUT, encoding="utf-8") as f:
        raw = [json.loads(line) for line in f]
    dup = sorted({(r["doc_id"], r["duplicate_of"]) for r in raw if r.get("duplicate_of")})
    out = {
        "스키마": {k: type(v).__name__ for k, v in first.items()},
        "원본 줄(쪽) 수": len(raw), "원본 문서 수": len({r["doc_id"] for r in raw}),
        "중복 문서": [list(x) for x in dup], "문서 수": len(docs), "쪽 수": sum(pages_per.values()),
        "문서별 쪽 수": pages_per, "문서별 글자 수": chars_per,
        "쪽 글자 수": page_chars, "쪽 글자 수 요약": summary(page_chars),
        "빈 쪽": len(empty), "50자 미만 쪽": sum(x < 50 for x in page_chars),
        "쪽 글자 수 이상치(평균+3표준편차 초과)": sum(x > statistics.mean(page_chars) + 3 * statistics.pstdev(page_chars) for x in page_chars),
        "문단 길이": para, "문단 길이 요약": summary(para), "문단 1000자 초과": sum(x > 1000 for x in para),
        "표 길이": tbl_chars, "표 길이 요약": summary(tbl_chars), "표 800자 초과": sum(x > 800 for x in tbl_chars), "표 1000자 초과": sum(x > 1000 for x in tbl_chars),
        "표 행 수 요약": summary(tbl_rows), "쪽당 표 수 분포": dict(sorted(Counter(tbl_per_page).items())),
        "표가 있는 쪽": sum(x > 0 for x in tbl_per_page), "마크다운 표(쪽 단위)": len(tbl_chars), "HTML 표": html_tables,
        "문서별 표 비율": tbl_ratio, "표 비율 전체": round(sum(tbl_chars) / sum(chars_per.values()), 3),
        "요구사항 덩어리": len(req_len), "요구사항 길이": req_len, "요구사항 길이 요약": summary(req_len),
        "요구사항 1800자 초과": sum(x > 1800 for x in req_len),
        "요구사항 번호 앞머리": dict(req_codes.most_common(12)), "요구사항 번호 앞머리 종류": len(req_codes),
        "요구사항이 있는 문서": sum(has_req.values()),
        "제목 후보 줄": dict(heads),
    }
    return out


def main(root: Path) -> dict:
    out = explore(root)
    slim = {k: v for k, v in out.items() if k not in ("쪽 글자 수", "문단 길이", "표 길이", "요구사항 길이", "문서별 쪽 수", "문서별 글자 수", "문서별 표 비율")}
    (root / "data" / "processed" / "chunk_input_exploration.json").write_text(json.dumps(slim, ensure_ascii=False, indent=1), encoding="utf-8")
    return slim


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()), ensure_ascii=False, indent=1))
