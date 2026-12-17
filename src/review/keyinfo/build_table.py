"""문서별 결과표를 만든다: 후보 쪽, 장 제목, PDF 글자층 자동 대조.

사람 눈 확인 결과는 여기서 만들지 않는다(eye_check.csv를 따로 읽어 합친다).
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import candidates as K  # noqa: E402
import chapters as C  # noqa: E402
import keytokens as T  # noqa: E402
import pdf_index as P  # noqa: E402

INFOS = ["요구조건", "대상기관", "예산", "제출방식"]


def build(jsonl: Path, pdf_dir: Path) -> list[dict]:
    docs = C.load_pages(jsonl)
    names = {k: next(iter(v.values()))["doc"] for k, v in docs.items()}
    ix = P.index(pdf_dir, names)
    rows = []
    for did, pages in docs.items():
        chap = C.chapter_map(pages)
        cand = K.find(pages)
        pdf = pymupdf.open(ix[did])
        row = {"doc_id": did, "사업명": names[did].split("_", 1)[-1].strip(), "전체쪽수": len(pages)}
        for info in INFOS:
            body, front = cand[info]["본문"], cand[info]["표지목차"]
            # 대상기관·예산은 표지·목차 쪽에 먼저 나오는 일이 많아 그 쪽을 대표로, 나머지는 본문 1순위
            main = body[0][0] if body else None
            if info in ("대상기관", "예산") and front:
                main = front[0]
            row[f"{info}_후보수"] = len(body)
            row[f"{info}_본문쪽"] = " ".join(str(p) for p, _ in body[:K.TOP])
            row[f"{info}_표지목차쪽"] = " ".join(map(str, front))
            row[f"{info}_대표쪽"] = main if main else (front[0] if front else None)
            row[f"{info}_대표쪽구분"] = "" if row[f"{info}_대표쪽"] is None else ("표지·목차" if row[f"{info}_대표쪽"] <= C.FRONT else "본문")
            rep = row[f"{info}_대표쪽"]
            row[f"{info}_장"] = chap[rep] if rep else ""
            # 자동 대조: 대표쪽 + 표지목차쪽
            ok = tot = 0
            for p in ([rep] if rep else []) + [f for f in front if f != rep]:
                ptxt = pdf[p - 1].get_text()
                for tk in T.tokens(info, pages[p]["text"]):
                    tot += 1
                    ok += T.in_pdf(info, tk, ptxt)
            row[f"{info}_자동대조"] = f"{ok}/{tot}" if tot else "값없음"
        rows.append(row)
    return rows
