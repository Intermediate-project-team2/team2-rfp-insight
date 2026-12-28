"""V1 최종본(data/parsed/final/)에서 목차와 빈칸 서식을 빼고, 일정표를 [작업, 기간] 표로 바꾸고, 표의 이음을 표시해 새 파싱 버전으로 저장한다.

사용(저장소 루트에서):
  python -X utf8 -m src.parsers.v1_trim --root <데이터 폴더>          # -> data/parsed/v1-trim/
  --originals <폴더>      원본 HWP 가 있는 폴더. 생략하면 data/raw/originals
  --parse-version <이름>  결과를 data/parsed/<이름>/ 에 쓴다. 생략하면 v1-trim

이미 파일이 있는 버전 폴더에는 쓰지 않고 멈춘다. 원본을 찾지 못하거나 읽지 못한 문서가 있으면 아무것도 쓰지 않고 멈춘다.
"""
import argparse
from pathlib import Path

from .build import VERSION, main

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--originals", type=Path)
    ap.add_argument("--parse-version", default=VERSION)
    a = ap.parse_args()
    main(a.root, a.originals, a.parse_version)
