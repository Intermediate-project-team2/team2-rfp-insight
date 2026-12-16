"""보고서 세션이 읽을 결론 요약(원문 인용 없음)을 측정값으로 만든다."""
from datetime import datetime

from .paths import PDF_BASIS, PDF_PAGES, ROOT, SUMMARY


def pct(a, b):
    return f"{a / b * 100:.2f}%" if b else "미측정"


def top(series, n=3, fmt="{:,.0f}"):
    """문서번호(값) 상위 n개. 값이 0인 문서는 빼고, 모두 0이면 '없음'."""
    return ", ".join(f"{i}({fmt.format(v)})" for i, v in series.nlargest(n).items() if v) or "없음"


def review_section(review):
    """행 단위 대조(src/review/) 결과. 3절까지의 값과 세는 단위가 달라 따로 적는다."""
    if review is None:
        return []
    return [
        "## 3-2. 행 단위 대조 (`src/review/`, 위 값과 기준이 다르니 섞지 않는다)",
        "",
        "| 항목 | " + " | ".join(review.columns) + " |",
        "|---|" + "---|" * len(review.columns),
        *["| " + " | ".join([str(k), *[f"{v:,.0f}" for v in row]]) + " |" for k, row in review.fillna(0).iterrows()],
        "",
        "- HWP 직접의 '없음'에는 일부러 지운 목차, 한 칸에 편 안쪽 표, 서식·도식으로 바꿔 적은 표가 들어 있어 누락으로 세지 않는다.",
        "",
    ]


def write_summary(eda, text, tables, mismatches, times, hwp_errors, review=None):
    """eda: {항목: 값}, 나머지는 compare 의 결과표."""
    t, b = text.sum(), tables.sum()
    stamp = datetime.fromtimestamp(PDF_PAGES.stat().st_mtime).strftime("%m-%d %H:%M")
    rows_pct = tables["행_PDF표에똑같이있음"] / tables["HWP행"] * 100
    lines = [
        "# 03 HWP 직접 파싱 · PDF 변환 후 파싱 비교 요약",
        "",
        f"- 만든 시각: {datetime.now():%m-%d %H:%M} / 노트북: `notebooks/03_hwp_pdf_comparison.ipynb`",
        f"- PDF 쪽 기준: {PDF_BASIS} (`{PDF_PAGES.relative_to(ROOT).as_posix()}`, {stamp})",
        f"- 비교 대상: HWP 원본 {len(text)}건 (원본이 PDF인 {eda['원본 PDF']}건 제외)",
        "- 수치 저장: `notebooks/중간결과/03_비교/*.csv`",
        "",
        "## 1. 원본 100건",
        "",
        "| 항목 | 값 |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in eda.items()],
        "",
        "## 2. 글 (한글·영문·숫자만, 병합 칸 반복 제거 후)",
        "",
        "| 항목 | 값 |",
        "|---|---|",
        f"| 글자 수 HWP / PDF | {t.HWP글자:,.0f} / {t.PDF글자:,.0f} |",
        f"| 글자 종류별 개수가 HWP에만 더 있음 | {t.HWP에만:,.0f} ({pct(t.HWP에만, t.HWP글자)}) |",
        f"| PDF에만 더 있음 | {t.PDF에만:,.0f} ({pct(t.PDF에만, t.PDF글자)}), 그림 속 OCR 제외 시 {t['PDF에만_그림OCR제외']:,.0f} |",
        f"| PDF에만 더 있음 (HWP 원본 문단 기록 전체와 대조, 그림 OCR 제외) | {t.PDF에만_HWP원기록대비:,.0f} |",
        f"| HWP 조각(최대 20자) 중 PDF에서 이어진 글로 못 찾음 | {t['HWP조각_PDF에서못찾음']:,.0f}/{t.HWP조각:,.0f} ({pct(t['HWP조각_PDF에서못찾음'], t.HWP조각)}) |",
        f"| 반대 방향 | {t['PDF조각_HWP에서못찾음']:,.0f}/{t.PDF조각:,.0f} ({pct(t['PDF조각_HWP에서못찾음'], t.PDF조각)}) |",
        f"| 글꼴 전용 기호·깨짐 후보 HWP / PDF | {t.HWP깨짐후보:,.0f} / {t.PDF깨짐후보:,.0f} |",
        "",
        "- 글자 수 차이는 누락률이 아니다. 순서·위치는 조각 찾기로 따로 보았고, 쪽 넘김·읽기 순서 차이도 '못 찾음'에 들어간다.",
        f"- HWP에만 있는 글자 상위: {top(text.HWP에만)}",
        f"- PDF에만 있는 글자(그림 OCR 제외) 상위: {top(text['PDF에만_그림OCR제외'])}",
        f"- PDF 깨짐 후보 상위: {top(text.PDF깨짐후보)}",
        "",
        "## 3. 표",
        "",
        "| 항목 | HWP 직접 | PDF 파서 |",
        "|---|---|---|",
        f"| 표 수 | {b.HWP표:,.0f} | {b.PDF표:,.0f} |",
        f"| 2행·2열 이상 | {b.HWP표_2x2이상:,.0f} | {b.PDF표_2x2이상:,.0f} |",
        f"| 병합 칸이 있는 표 | {b.HWP병합표:,.0f} | {b.PDF병합표:,.0f} |",
        f"| 안쪽 표 | {b.HWP안쪽표있음:,.0f} (안쪽 표를 품은 표) | {b.PDF안쪽표표시:,.0f} ('표 안의 표' 표시) |",
        "",
        f"- HWP 표의 칸 값이 PDF 표 어딘가에 있음: {pct(b['칸_PDF표에있음'], b.HWP칸)}",
        f"- HWP 표의 행이 PDF 표에 똑같이 있음: {pct(b['행_PDF표에똑같이있음'], b.HWP행)}",
        f"- HWP 2×2 이상 표 중 PDF 표와 1:1 대응(칸 값 80% 이상 겹침): {pct(b.대응된표, b.대응대상표)}. "
        f"대응한 표 중 행·열 수까지 같음: {pct(b.대응표_행열일치, b.대응된표)}, "
        f"병합으로 똑같아진 행·열을 합친 뒤에는 {pct(b.대응표_병합정리후일치, b.대응된표)}",
        "- 표 수가 많거나 적은 것은 정확도가 아니다(쪽에서 나뉜 표, 1칸 글상자 처리 차이). 칸 위치의 눈 대조는 미측정.",
        f"- 행 일치율이 낮은 문서: {', '.join(f'{i}({v:.1f}%)' for i, v in rows_pct.nsmallest(3).items())}",
        f"- 행·열 수가 다른 대응 표: {len(mismatches):,}개 (그중 병합 정리 후에도 다른 표 {int((~mismatches.병합정리후_일치).sum()):,}개, 목록 `03_비교/표_행열불일치.csv`)",
        "",
        *review_section(review),
        "## 4. 처리 시간·실패",
        "",
        f"- HWP 직접 파싱: 합계 {times.HWP직접_초.sum():.0f}초 (문서 중앙값 {times.HWP직접_초.median():.2f}초, 1건씩 실행)",
        f"- PDF 파서: 문서별 처리 시간 합 {times.PDF파서_초.sum():,.0f}초 (중앙값 {times.PDF파서_초.median():.1f}초, 여러 건 동시 실행 중 잰 값, OCR 포함, 노트북 02 실행에서 측정)",
        "- HWP→PDF 변환 시간: 미측정. 두 시간은 실행 조건이 달라 배수로 비교하지 않는다.",
        f"- 실행 실패: HWP {len(hwp_errors)}건, PDF {eda['PDF 파서 실패 문서']}건",
        "",
        "## 5. 확인된 실패·한계 사례",
        "",
        f"- HWP 직접 파서(노트북 01): 안쪽 표를 바깥 칸에 펼칠 때 병합 값을 반복해 적는다. 늘어난 글자 {t.HWP안쪽표반복글자:,.0f}자, 상위 {top(text.HWP안쪽표반복글자)}. 비교에서는 이 반복을 없앴다.",
        "- HWP 직접 파싱 결과에는 쪽 번호가 없어 근거 쪽을 표시할 수 없다.",
        f"- PDF 파서 글의 글꼴 전용 기호·깨짐 후보: {t.PDF깨짐후보:,.0f}자" + (" (HWP 96건 기준 남은 것 없음)." if not t.PDF깨짐후보 else " (HWP 보정 전 결과 기준. 최종본 수치는 1절 참조)."),
        "- PDF 파서: 표가 쪽에서 나뉘고, 글·표 읽기 순서가 달라질 수 있다(조각 못 찾음에 포함, 원인별 분리는 미측정).",
        f"- PDF에만 있는 글자가 많은 문서는 HWP 원본 문단 기록에도 없는 글자가 대부분이다: {top(text.PDF에만_HWP원기록대비)}. 원인(자동 번호, 쪽마다 반복 인쇄된 표 머리행, 남은 머리말 등)은 미확인.",
        "",
        "## 6. 결론",
        "",
        "- 글자 종류별 개수로 보면 두 방식의 글은 거의 같다(개수 비교이므로 순서·위치까지 같다는 뜻은 아니다). 차이만으로 어느 쪽이 더 정확한지는 판단하지 않는다.",
        "- 표의 병합·행열 구조는 HWP 파일 기록이 직접적인 기준이고, PDF 파서는 선·좌표로 되살려 일부가 달라진다.",
        "- 쪽 근거가 필요한 RAG 답변에는 PDF 경로가 필요하다. HWP 직접 결과는 표 검증·보정의 대조 자료로 쓸 수 있다. "
        "단, 원본이 PDF인 문서에는 HWP 방식을 적용할 수 없다.",
        "",
    ]
    SUMMARY.write_text("\n".join(lines), encoding="utf-8")
    return SUMMARY
