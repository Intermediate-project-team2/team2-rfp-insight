"""같은 HWP 96건을 문서 번호로 짝지어 비교."""
import pandas as pd

from . import measure as m


def hwp_lines(result):
    """HWP 블록 → 글 줄 목록 (표는 병합 반복 없이 칸 단위)."""
    lines = []
    for kind, value in result["blocks"]:
        items = m.once(value) if kind == "table" else value.split("\n")
        lines += [m.clean(x) for x in items]
    return lines


def pdf_lines(result, figure_ocr=True):
    lines = []
    for page in result["pages"]:
        lines += m.markdown_text(page if figure_ocr else m.strip_figure_ocr(page))
    return lines


def odd_chars(text):
    """글꼴 전용 기호·깨진 글자 후보 수."""
    return sum(0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 or c == "�" for c in text)


def compare_text(hwp, pdf, ids):
    """문서별 글자 수, 양쪽에만 있는 글자, 그대로 찾지 못한 조각."""
    rows, examples = [], {}
    for name, doc_id in ids.items():
        h, p, p0 = hwp_lines(hwp[name]), pdf_lines(pdf[name]), pdf_lines(pdf[name], figure_ocr=False)
        ht, pt = "\n".join(h), "\n".join(p)
        only_h, only_p = m.char_diff(ht, pt)
        _, only_p0 = m.char_diff(ht, "\n".join(p0))
        miss_h, n_h = m.unfound(h, pt)
        miss_p, n_p = m.unfound(p, ht)
        _, beyond_raw = m.char_diff(hwp[name]["raw"], "\n".join(p0))  # 파서를 거치기 전 문단 기록과 대조
        rows.append({"doc_id": doc_id, "HWP글자": len(m.norm(ht)), "PDF글자": len(m.norm(pt)),
                     "HWP에만": only_h, "PDF에만": only_p, "PDF에만_그림OCR제외": only_p0,
                     "PDF에만_HWP원기록대비": beyond_raw,
                     "HWP조각": n_h, "HWP조각_PDF에서못찾음": len(miss_h),
                     "PDF조각": n_p, "PDF조각_HWP에서못찾음": len(miss_p),
                     "HWP안쪽표반복글자": hwp[name]["repeated"],
                     "HWP깨짐후보": odd_chars(ht), "PDF깨짐후보": odd_chars(pt)})
        examples[doc_id] = {"HWP에만": miss_h, "PDF에만": miss_p}
    df = pd.DataFrame(rows).set_index("doc_id").sort_index()
    df["HWP에만_%"] = (df.HWP에만 / df.HWP글자 * 100).round(2)
    df["HWP조각_못찾음_%"] = (df.HWP조각_PDF에서못찾음 / df.HWP조각 * 100).round(2)
    return df, examples


def compare_tables(hwp, pdf, ids):
    """문서별 표 개수·병합·안쪽 표, 칸·행 보존, 1:1 대응한 표의 행·열 일치."""
    rows, mismatches = [], []
    for name, doc_id in ids.items():
        hwp_grids = [t["grid"] for t in hwp[name]["tables"]]
        pages, pdf_grids = [], []
        for page, source in pdf[name]["tables"]:
            for grid in m.html_grids(source):
                pages.append(page)
                pdf_grids.append(grid)
        cells = {v for g in pdf_grids for v in m.cell_set(g)}
        keys = {k for g in pdf_grids for k in m.row_keys(g)}
        h_cells = [v for g in hwp_grids for v in m.cell_set(g)]
        h_rows = [k for g in hwp_grids if min(m.shape(g)) >= 2 for k in m.row_keys(g)]
        pairs = m.match_tables(hwp_grids, pdf_grids)
        matched = [(i, j) for i, j in pairs if j is not None]
        same = [(i, j) for i, j in matched if m.shape(hwp_grids[i]) == m.shape(pdf_grids[j])]
        merged_same = [(i, j) for i, j in matched
                       if m.shape(m.collapse(hwp_grids[i])) == m.shape(m.collapse(pdf_grids[j]))]
        mismatches += [{"doc_id": doc_id, "PDF쪽": pages[j], "HWP표순번": i + 1,
                        "HWP행열": m.shape(hwp_grids[i]), "PDF행열": m.shape(pdf_grids[j]),
                        "병합정리후_일치": (i, j) in merged_same}
                       for i, j in matched if (i, j) not in same]
        rows.append({
            "doc_id": doc_id,
            "HWP표": len(hwp_grids), "HWP표_2x2이상": sum(min(m.shape(g)) >= 2 for g in hwp_grids),
            "HWP병합표": sum(t["merged"] for t in hwp[name]["tables"]),
            "HWP안쪽표있음": sum(t["nested"] for t in hwp[name]["tables"]),
            "PDF표": len(pdf[name]["tables"]), "PDF표_2x2이상": sum(min(m.shape(g)) >= 2 for g in pdf_grids),
            "PDF병합표": sum("rowspan" in s or "colspan" in s for _, s in pdf[name]["tables"]),
            "PDF안쪽표표시": sum("[표 안의 표]" in s for _, s in pdf[name]["tables"]),
            "HWP칸": len(h_cells), "칸_PDF표에있음": sum(v in cells for v in h_cells),
            "HWP행": len(h_rows), "행_PDF표에똑같이있음": sum(k in keys for k in h_rows),
            "대응대상표": len(pairs), "대응된표": len(matched), "대응표_행열일치": len(same),
            "대응표_병합정리후일치": len(merged_same)})
    return pd.DataFrame(rows).set_index("doc_id").sort_index(), pd.DataFrame(mismatches)


def compare_time(hwp, docs, ids):
    """문서별 처리 시간(초). HWP→PDF 변환 시간은 기록이 없어 넣지 않는다."""
    return pd.DataFrame([{"doc_id": i, "HWP직접_초": round(hwp[n]["seconds"], 3),
                          "PDF파서_초": float(docs.loc[n, "처리_초"]), "PDF쪽": int(docs.loc[n, "쪽"])}
                         for n, i in ids.items()]).set_index("doc_id").sort_index()
