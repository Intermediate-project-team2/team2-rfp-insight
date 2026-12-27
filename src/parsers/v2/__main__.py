"""파싱 V2 실행: 폴더의 HWP, HWPX, PDF 를 모두 읽어 문서마다 JSON 과 마크다운으로 저장한다.

사용(저장소 루트에서):
  python -X utf8 -m src.parsers.v2 --root <데이터 폴더>            # data/raw/originals/ -> data/parsed/v2/
  --input <폴더>          원본이 있는 폴더(하위 폴더도 찾는다). 생략하면 data/raw/originals
  --parse-version <이름>  결과를 data/parsed/<이름>/ 에 쓴다. 생략하면 v2
  --keep-forms            서식의 내용을 버리지 않고 모두 남긴다(보안 서식과 기준 서식은 이 옵션이 없어도 남긴다)
  --keep-toc              목차만 있는 쪽을 버리지 않는다
  --no-ocr                OCR을 끈다. 그림의 글자를 읽지 않는다(OCR은 맥에서만 된다)

이미 파일이 있는 버전 폴더에는 쓰지 않고 멈춘다. 읽지 못한 문서가 있으면 나머지를 끝까지 읽은 뒤 종료 코드 1 로 끝난다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

from .. import data_paths as P
from .document import parse
from .markdown import to_markdown
from .review import write_review


def parse_folder(folder, out, **options):
    """폴더의 문서를 모두 읽어 저장하고 점검표를 돌려준다. 반환: (점검표, 서식 목록). 한 문서가 실패해도 나머지는 계속한다.

    options: parse() 에 넘길 설정(keep_forms, keep_toc, use_ocr)"""
    made = out.parent.resolve()                                   # 결과 폴더(parsed) 안의 파일은 원본이 아니다
    if folder.resolve().is_relative_to(made):                     # 원본까지 들어 있는 폴더라면 결과 폴더 하나만 뺀다
        made = out.resolve()
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".hwp", ".hwpx", ".pdf")
                   and made not in p.absolute().resolve().parents and not any(part.startswith((".", "~")) for part in p.relative_to(folder).parts))
    if not files:
        raise FileNotFoundError(f"{folder.resolve()} 폴더에 HWP, HWPX, PDF가 없습니다. --input 을 확인하세요.")
    (out / "review").mkdir(parents=True, exist_ok=True)
    report, forms = [], []
    for i, path in enumerate(files, 1):
        start = time.time()
        row = {"파일": path.name, "상태": "정상"}
        try:
            doc, result, parts = parse(path, **options)
            (out / f"{path.name}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            (out / f"{path.name}.md").write_text(to_markdown(doc), encoding="utf-8")
            (out / "review" / f"{path.name}.json").write_text(json.dumps(parts, ensure_ascii=False, indent=1), encoding="utf-8")
            row |= result
            listed = [(b, "버림", b["dropped"]) for b in doc["blocks"] if b["type"] == "form"]
            listed += [(f, f"남김({f['why']})", 0) for f in doc["kept_forms"]]
            forms += [{"파일": path.name, "서식": f["name"], "제목": f["title"], "첫 쪽": f["pages"][0], "끝 쪽": f["pages"][-1], "처리": done, "버린 글자": size}
                      for f, done, size in sorted(listed, key=lambda x: x[0]["pages"])]
            if result["확인할 점"]:
                row["상태"] = "확인 필요"
        except KeyboardInterrupt:
            raise
        except BaseException as e:                                # rhwp 내부 오류는 Exception이 아닐 수 있다
            row |= {"상태": "실패", "확인할 점": f"{type(e).__name__}: {e}"[:200]}
        report.append(row | {"초": round(time.time() - start, 1)})
        print(f"[{i}/{len(files)}] {row['상태']}  {path.name}")
    columns = ["파일", "상태", "쪽", "글자", "빠진 글자", "표", "쪽을 넘는 표", "일정표", "그림", "읽은 그림", "버린 서식", "남긴 서식", "버린 목차", "초", "확인할 점"]
    table = pd.DataFrame(report, columns=columns)
    table = table.astype({c: "Int64" for c in columns[2:12]})
    table = table.sort_values("상태", key=lambda s: s.map({"실패": 0, "확인 필요": 1, "정상": 2}), kind="stable", ignore_index=True)
    return table, pd.DataFrame(forms, columns=["파일", "서식", "제목", "첫 쪽", "끝 쪽", "처리", "버린 글자"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m src.parsers.v2", description="파싱 V2 실행(설명은 이 파일 맨 위)")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3], help="데이터 폴더(기본: 저장소 루트)")
    ap.add_argument("--input", type=Path, help=f"원본이 있는 폴더(기본: 데이터 폴더의 {P.ORIGINALS})")
    ap.add_argument("--parse-version", default="v2", help=f"파싱본의 버전. {P.PARSED}/<이름>/ 에 쓴다(기본: v2)")
    ap.add_argument("--keep-forms", action="store_true", help="서식의 내용을 모두 남긴다")
    ap.add_argument("--keep-toc", action="store_true", help="목차만 있는 쪽을 남긴다")
    ap.add_argument("--no-ocr", action="store_true", help="OCR을 끈다. 그림의 글자를 읽지 않는다")
    a = ap.parse_args(argv)
    try:
        if not a.parse_version:                                   # 빈 이름은 final_dir 이 기준 폴더로 읽는다
            raise ValueError("파싱 버전 이름이 비어 있다.")
        out = a.root / P.final_dir(a.parse_version)
    except ValueError as e:
        sys.exit(str(e))
    if out.is_dir() and any(out.iterdir()):
        sys.exit(f"이미 있는 버전 폴더에는 쓰지 않는다: {out}. 다른 버전 이름을 주거나 폴더를 지운다.")
    try:
        report, forms = parse_folder(a.input or a.root / P.ORIGINALS, out, keep_forms=a.keep_forms, keep_toc=a.keep_toc, use_ocr=not a.no_ocr)
    except FileNotFoundError as e:
        sys.exit(str(e))
    report.to_csv(out / "report.csv", index=False, encoding="utf-8-sig")
    forms.to_csv(out / "forms.csv", index=False, encoding="utf-8-sig")
    write_review(out)
    print(report["상태"].value_counts().to_string())
    print(f"결과: {out}")
    if (report["상태"] == "실패").any():
        sys.exit(1)


if __name__ == "__main__":
    main()
