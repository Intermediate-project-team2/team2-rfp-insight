"""청킹 검증에서 나온 이상 사례를 저장된 결과 파일에서 다시 재서, 원인 단계별로 분류한 표를 만든다.

사용(프로젝트 루트에서): python -I -X utf8 src/pipelines/trace_anomalies.py [루트]
입력: data/processed/ 의 검사 결과(품질검사·규칙확인·경계검토표·검사), data/processed/structure_chunks.jsonl, 파싱_최종본/tables.jsonl, PDF/ (쪽 높이)
출력: improvement/anomaly_measures.json (실측값, 개선 이력 점검이 읽는다), improvement/anomaly_trace.md (분류 표)

원문(RFP 본문·청크 본문)은 출력에 넣지 않는다. 문서 번호와 건수만 적는다.
"""
import csv
import json
import os
import sys
import unicodedata
from collections import Counter
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
CH = root / "data" / "processed"
OUT = root / "improvement"
OUT.mkdir(exist_ok=True)

# 같은 내용을 가리키는 결과 파일 이름 후보(앞의 것부터 찾는다). 청킹 쪽 파일 이름이 바뀌어도 읽을 수 있게 한다.
ALIASES = {
    "quality": ["청킹_품질검사.json", "chunk_quality_check.json"],
    "rules": ["청킹_규칙확인.json", "chunk_rule_check.json"],
    "boundary": ["청킹_경계검토표.csv", "chunk_boundary_review.csv"],
    "check": ["청킹_검사.json", "chunk_check.json"],
}


def pick(kind: str) -> Path:
    for name in ALIASES[kind]:
        if (CH / name).exists():
            return CH / name
    raise FileNotFoundError(f"data/processed/ 에서 {kind} 결과 파일을 찾지 못했다: {ALIASES[kind]}")


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> dict:
    quality = jload(pick("quality"))["구조 기반"]
    rules = jload(pick("rules"))
    check = jload(pick("check"))["구조 기반"]
    ev = quality["근거 보존"]
    m: dict = {}

    # 1. 표 ID 연결이 불확실한 곳
    link = rules.get("표 ID 연결 일치도") or rules["표 ID 연결 점수"]      # 청킹 쪽에서 '점수'를 '일치도'로 바꾼 이름도 읽는다
    m["table_id_uncertain"] = next(v for k, v in link.items() if k.startswith("낮은"))
    m["table_id_uncertain_same_count"] = link["그중 쪽의 HTML 표 수와 마크다운 표 수가 같음"]
    m["table_id_uncertain_order_match"] = link["그중 n번째 HTML 표를 n번째 마크다운 표에 이은 것과 같음"]

    # 2. 쪽을 넘는 표 이음 판정 미정: 표 좌표(파싱 결과의 bbox)와 PDF 쪽 높이로 한 번 더 본다
    tb = {}
    for line in (root / "파싱_최종본" / "tables.jsonl").read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        tb[d["table_id"]] = d
    doc_of = {t["table_id"][:4]: t["doc"] for t in tb.values()}
    nfc = lambda s: unicodedata.normalize("NFC", s).strip()
    has_pdf = (root / "PDF").is_dir()
    pdfs = {nfc(os.path.splitext(f)[0]): f for f in os.listdir(root / "PDF") if f.lower().endswith(".pdf")} if has_pdf else {}
    import pymupdf
    opened = {}

    def page_height(doc_id: str, page: int):
        f = pdfs.get(nfc(doc_of[doc_id]))
        if f is None:
            return None
        if f not in opened:
            opened[f] = pymupdf.open(root / "PDF" / f)
        return opened[f][page - 1].rect.height

    rows = list(csv.DictReader(open(pick("boundary"), encoding="utf-8-sig", newline="")))
    cross = Counter()
    for r in rows:
        a, b = tb.get(r["앞 표 ID"]), tb.get(r["다음 표 ID"])
        h = page_height(r["문서"], int(r["앞 쪽"])) if a and b else None
        if h is None:
            r["_coord"] = "판단 불가"
            continue
        ok = (h - a["bbox"][3] <= 100 and b["bbox"][1] <= 95
              and abs(a["bbox"][0] - b["bbox"][0]) <= 5 and abs(a["bbox"][2] - b["bbox"][2]) <= 5)
        r["_coord"] = "이어질 위치" if ok else "아닌 위치"
        cross[(r["근거 종합"], r["_coord"])] += 1
    lab_join, lab_new = cross[("이어짐", "이어질 위치")], cross[("새 표", "이어질 위치")]
    m["boundary_total"] = len(rows)
    m["boundary_undecided"] = sum(r["근거 종합"] == "미정" for r in rows)
    m["boundary_undecided_header_repeated"] = sum(r["근거 종합"] == "미정" and r["머리 행 반복"] == "예" for r in rows)
    m["boundary_undecided_coord_join"] = cross[("미정", "이어질 위치")]
    m["boundary_undecided_coord_not"] = cross[("미정", "아닌 위치")]
    m["boundary_coord_precision_on_labeled"] = round(lab_join / (lab_join + lab_new), 3) if lab_join + lab_new else None
    m["boundary_coord_recall_on_labeled"] = round(lab_join / max(1, sum(r["근거 종합"] == "이어짐" for r in rows)), 3)
    m["boundary_undecided_no_header_not_joined"] = sum(
        r["근거 종합"] == "미정" and r["머리 행 반복"] == "아니오" and r["자동 판정"] == "아니었음" for r in rows)
    m["boundary_confirmed_join_not_joined_no_header"] = sum(
        r["근거 종합"] == "이어짐" and r["머리 행 반복"] == "아니오" and r["자동 판정"] == "아니었음" for r in rows)

    if not has_pdf:       # 쪽 높이를 못 재면 좌표로 낸 값은 0 이 아니라 측정 불가
        for k in ("boundary_undecided_coord_join", "boundary_undecided_coord_not", "boundary_coord_precision_on_labeled", "boundary_coord_recall_on_labeled"):
            m[k] = None

    # 3. 금액
    amt, vat = ev["사업예산 금액"], ev["부가세 표기"]
    m["amount_targets"] = amt["대상"]
    m["amount_not_found"] = amt["대상"] - amt["금액을 청크에서 찾음"]
    m["amount_not_found_docs"] = ev["문서 목록"].get("금액을 청크에서 찾지 못한 문서", [])
    m["amount_label_same_chunk"] = amt["금액과 예산 항목명이 같은 청크에 있음"]
    m["amount_label_vat_together"] = amt["금액·예산 항목명·부가세 표기가 같은 청크에 동시에 있음"]
    m["vat_targets"] = vat["대상(vat_included 가 있고 금액을 청크에서 찾은 문서)"]
    m["vat_match_metadata"] = vat["메타데이터와 같음"]
    m["vat_not_near_amount"] = vat["금액 곁(앞뒤 80자)에 부가세 표기 없음"]
    m["amount_triple_missing_docs"] = ev["문서 목록"].get("금액·항목명·부가세가 같은 청크에 동시에 없는 문서", [])

    # 4. 사업예산 인용문, 7. 입찰 마감 인용문
    for key, label in (("budget_quote", "사업예산 인용문"), ("deadline_quote", "입찰 마감 인용문")):
        e = ev[label]
        m[f"{key}_targets"] = e["대상"]
        m[f"{key}_in_one_chunk"] = e.get("인용문이 한 청크 안에 있음", 0)
        m[f"{key}_hwp_only"] = sum(v for k, v in e.items() if "HWP 원본에만 있음" in k)
        m[f"{key}_no_hwp"] = sum(v for k, v in e.items() if "HWP 원본이 없어" in k)
        m[f"{key}_neither"] = sum(v for k, v in e.items() if "어디에도 없음" in k)
        m[f"{key}_external_mark"] = e.get("문서 밖 출처(나라장터 표기) → 대상에서 제외", 0)
        m[f"{key}_split_across_chunks"] = sum(v for k, v in e.items() if k.startswith("한 청크에 없음"))

    # 6. 공고번호
    nt = ev["공고번호"]
    m["notice_targets"] = nt["대상"]
    m["notice_not_in_doc"] = sum(v for k, v in nt.items() if k.startswith("원문에 없음 → 파싱 텍스트·HWP"))
    m["notice_no_hwp"] = sum(v for k, v in nt.items() if "HWP 원본이 없어" in k)
    m["notice_hwp_only"] = sum(v for k, v in nt.items() if "HWP 원본에만 있음" in k)

    # 원본 HWP 없이 PDF만 있는 문서: 공고번호·나라장터 값이 PDF 원본 글자 층에 있는지 직접 본다
    hwp_ref = root / "parsed" / "hwp_reference.jsonl"      # HWP 원본이 있는 Windows 에서만 생기는 선택 파일
    if not hwp_ref.exists():
        for k in [k for k in m if k.endswith(("_hwp_only", "_neither")) or k == "notice_not_in_doc"]:
            m[k] = None
    if not (hwp_ref.exists() and has_pdf):
        m["pdf_only_docs"] = m["pdf_only_notice_found_in_pdf_text"] = None
    else:
        hwp_docs = {nfc(json.loads(x)["doc"]) for x in hwp_ref.read_text(encoding="utf-8").splitlines()}
        meta = list(csv.DictReader(open(root / "공유자료" / "최종" / "메타데이터_98건.csv", encoding="utf-8-sig", newline="")))
        names = {r["doc_id"]: nfc(r["file_name"]).rsplit(".", 1)[0] for r in meta}
        only_pdf = [r for r in meta if names[r["doc_id"]] not in hwp_docs and names[r["doc_id"]] in pdfs]
        found = 0
        for r in only_pdf:
            doc = pymupdf.open(root / "PDF" / pdfs[names[r["doc_id"]]])
            txt = "".join(x for pg in doc for x in pg.get_text()).replace("-", "")
            txt = "".join(txt.split())
            no = "".join(r["notice_no"].replace("-", "").split())
            found += bool(no) and no in txt
        m["pdf_only_docs"] = [r["doc_id"] for r in only_pdf]
        m["pdf_only_notice_found_in_pdf_text"] = found

    # 5. 제목 경로가 없는 청크
    chunks = [json.loads(x) for x in (CH / "structure_chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    empty = [c for c in chunks if not c.get("heading_path")]
    m["heading_empty"] = len(empty)
    m["heading_empty_page_le3"] = sum(c["page_start"] <= 3 for c in empty)
    m["heading_empty_docs"] = len({c["doc_id"] for c in empty})

    # 8. 머리 행 없는 표 조각
    m["table_piece_no_header"] = check["그중 표 머리 행·번호 행이 없는 조각"]
    m["table_piece_no_header_le250"] = check["그중 머리 행이 250자 이하인데 없는 조각"]
    m["table_header_th_tags"] = sum("<th" in x for x in (root / "파싱_최종본" / "tables.jsonl").read_text(encoding="utf-8").splitlines())

    final = root / "파싱_최종본" / "rfp_parsed_final.jsonl"
    m["parsed_final_rows"] = sum(1 for _ in final.open(encoding="utf-8"))
    m["parsed_final_sha256_16"] = __import__("hashlib").sha256(final.read_bytes()).hexdigest()[:16]
    before = OUT / "before" / "manifest_before.json"        # 수정 전 청킹 결과 해시(있으면 지금 파일과 견준다)
    if before.exists():
        h0 = json.loads(before.read_text(encoding="utf-8"))["결과 해시"]
        sha = lambda f: __import__("hashlib").sha256((CH / f).read_bytes()).hexdigest()
        m["chunk_files_identical_to_before"] = all(h0.get(f) == sha(f) for f in ("baseline_1000_200.jsonl", "structure_chunks.jsonl"))
    m["chunks_structure"] = len(chunks)
    (OUT / "anomaly_measures.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

    na = lambda v, unit="": "측정 불가" if v is None else f"{v}{unit}"
    md = ["# 청킹 이상 사례 단계별 분류 (저장된 결과에서 다시 잰 값)", "",
          "원문은 넣지 않고 건수와 문서 번호만 적었다. 값은 `improvement/anomaly_measures.json`에 있다.", "",
          "| 이상 사례 | 실측 | 원인 단계 판단 | 근거 |", "|---|---|---|---|",
          f"| 표 ID 연결 불확실 | {m['table_id_uncertain']}개 | 청킹(연결 규칙), 오류 아님 | 쪽의 HTML 표 수와 마크다운 표 수가 같은 것 {m['table_id_uncertain_same_count']}개, n번째끼리 이은 것과 같은 것 {m['table_id_uncertain_order_match']}개 |",
          f"| 표 이음 판정 미정 | {m['boundary_undecided']}곳 | 파싱 오류 아님. 청킹 규칙의 한계와 판정 근거 부족 | 미정 중 다음 쪽 머리 행이 되풀이됨 {m['boundary_undecided_header_repeated']}곳(머리 행이 양쪽에 있어 청크 검색에 영향 적음), 표 좌표가 쪽을 이어 놓일 위치 {m['boundary_undecided_coord_join']}곳·아닌 위치 {m['boundary_undecided_coord_not']}곳. 좌표 규칙은 별도 판정이 있는 {lab_join + lab_new}곳에서 정밀도 {m['boundary_coord_precision_on_labeled']}, 재현율 {m['boundary_coord_recall_on_labeled']} |",
          f"| 금액 청크에서 못 찾음 | {m['amount_not_found']}건 {m['amount_not_found_docs']} | 메타데이터(외부 값·계산 값) | 나라장터 값이거나 항목 합계. 원본(HWP·PDF)에도 없음 |",
          f"| 금액 곁 부가세 표기 없음 | {m['vat_not_near_amount']}건 | 원문 표기 위치(판단 불가 일부) | 금액과 부가세 문구가 다른 줄·다른 쪽에 있음 |",
          f"| 예산 인용문 원문 미발견 | HWP에만 있음 {na(m['budget_quote_hwp_only'])}, 원본 없음 {m['budget_quote_no_hwp']}, 어디에도 없음 {na(m['budget_quote_neither'])}, 나라장터 표기 제외 {m['budget_quote_external_mark']} | 검증 코드(표 칸 구분 기호 미처리), 메타데이터(인용문 범위) | 수정 뒤 한 청크 안에 있음 {m['budget_quote_in_one_chunk']}/{m['budget_quote_targets']} |",
          f"| 입찰 마감 인용문 미발견 | HWP에만 있음 {na(m['deadline_quote_hwp_only'])}, 원본 없음 {m['deadline_quote_no_hwp']}, 나라장터 표기 제외 {m['deadline_quote_external_mark']} | 외부 공고 정보 | 인용문 자체가 '나라장터 …' 출처 표기 |",
          f"| 공고번호 미발견 | {'측정 불가' if m['notice_not_in_doc'] is None else str(m['notice_not_in_doc'] + m['notice_no_hwp']) + '건'} | 외부 공고 정보 | HWP 원본에도 없음 {na(m['notice_not_in_doc'], '건')}, 원본 HWP 없는 PDF 문서 {m['notice_no_hwp']}건(그중 PDF 글자 층에서 찾은 것 {'측정 불가' if m['pdf_only_docs'] is None else str(m['pdf_only_notice_found_in_pdf_text']) + '건'}) |",
          f"| 제목 경로 없음 | {m['heading_empty']}개 | 정상(표지·목차) | 1~3쪽에 있는 것 {m['heading_empty_page_le3']}개, {m['heading_empty_docs']}개 문서 |",
          f"| 머리 행 없는 표 조각 | {m['table_piece_no_header']}개 | 청킹 설계(머리 행 250자 상한) + 파싱이 머리 행을 표시하지 않음 | 250자 이하인데 없는 조각 {m['table_piece_no_header_le250']}개. 파싱 HTML에 `<th>` {m['table_header_th_tags']}개 |"]
    (OUT / "anomaly_trace.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return m


if __name__ == "__main__":
    res = main()
    print(f"이상 사례 실측 {len(res)}개 값 -> improvement/anomaly_measures.json, anomaly_trace.md")
