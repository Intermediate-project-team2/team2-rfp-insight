"""HWP 원본에 든 그림 파일과 변경 추적 흔적을 문서마다 센다.

사용: python -I -X utf8 src/review/hwp_features.py <프로젝트 루트>
변경 추적을 켜고 고친 문서에는 지운 글과 새로 쓴 글이 함께 저장된다. 화면과 PDF 에는 새로 쓴 글만 보이지만
파일을 바로 읽으면 둘이 이어져 나온다 (065번 42쪽 배점표).
"""
import os
import struct
import sys
import tempfile
import zlib
from collections import Counter
from pathlib import Path

import pythoncom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ole  # noqa: E402
from compare_text import nfc  # noqa: E402
from hwp_reference import DELETED, records, text_of, visible  # noqa: E402

INSERTED = 16      # 변경 추적으로 넣은 글


def features_of(path):
    """(그림 파일 수, 변경 추적 표시가 있는 문단 수, 지운 글이 남아 있는 문단 [(그대로 읽은 글, 보이는 글)])"""
    f = ole.OleFileIO(str(path))
    try:
        pictures = sum(1 for _ in f.root.OpenStorage("BinData", None, ole.MODE, None, 0).EnumElements())
    except pythoncom.com_error:              # 첨부 파일이 없는 문서
        pictures = 0
    packed = f.openstream("FileHeader").read()[36] & 1
    marked, deleted = 0, []
    for e in f.listdir():
        data = f.openstream(e).read()
        items = list(records(zlib.decompress(data, -15) if packed else data))
        for k, (tag, _, body) in enumerate(items):
            if tag != 67:
                continue
            marks = next((b for t, _, b in items[k + 1:k + 4] if t == 70), b"")
            kinds = {struct.unpack_from("<I", marks, i + 8)[0] >> 24 for i in range(0, len(marks) - 11, 12)}
            marked += bool(kinds & {INSERTED, DELETED})
            raw, seen = text_of(body).strip(), text_of(visible(body, marks)).strip()
            if raw != seen:
                deleted.append((raw, seen))
    return pictures, marked, deleted


def features(root):
    """{문서: (그림 파일 수, 변경 추적 문단 수, 지운 글이 남은 문단들)}"""
    paths, here, out = sorted((Path(root).resolve() / "원본").glob("*.hwp")), os.getcwd(), {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:       # ole.py 가 현재 폴더에 임시 복사본을 만든다
        os.chdir(tmp)
        try:
            for p in paths:
                out[nfc(p.stem)] = features_of(p)
        finally:
            os.chdir(here)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = features(sys.argv[1])
    print(f"HWP {len(res)}개, 그림 파일 {sum(v[0] for v in res.values()):,}개, "
          f"변경 추적이 있는 문서 {sum(v[1] > 0 for v in res.values())}개, 지운 글이 남은 문단 {sum(len(v[2]) for v in res.values())}개")
    print(Counter({k[:30]: len(v[2]) for k, v in res.items() if v[2]}))
