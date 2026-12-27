"""rhwp 0.8.1 이 읽지 못하거나 잘못 읽는 HWP 를 메모리에서 고친다. 원본 파일은 바꾸지 않는다.

- 스타일 이름에 깨진 글자가 있으면 문서를 열지 못한다 → 그 이름을 빈칸으로 바꾼다.
- 표의 설명(캡션) 안에 표가 있으면 안쪽 표를 읽지 못하고 HWPX 로 바꾸다 멈춘다 → 안쪽 표가 든 문단을 바깥 표 옆으로 옮긴다.
  표가 있던 자리와 옮긴 표의 앞에 숨은 글자를 넣어 두면, inner_table.py 가 [표 안의 표 1] 같은 이름으로 바꾼다.
- 그림의 순번과 그림 파일의 번호가 다르면 그림을 잃거나 다른 그림을 붙인다 → 그림이 가리키는 번호를 파일의 번호로 바꾼다.
- 작성자가 변경 추적으로 지운 글은 파일에 남아 있는데, rhwp 는 지웠다는 표시를 넘겨주지 않는다 → 그 글을 뺀다.

HWP 의 글과 표는 기록(종류, 깊이, 내용)이 이어진 것이다. 고칠 것이 없는 문서는 받은 그대로 돌려준다.
"""
import io
import struct
import zlib

import olefile

from .text import MOVED, MOVED_MAX

BIN_DATA, STYLE, PARA, TEXT, SHAPES, LINES, RANGES, CTRL, LIST, TABLE, PICTURE = 18, 26, 66, 67, 68, 69, 70, 71, 72, 77, 85     # 기록의 종류
TABLE_CTRL = b" lbt"
DELETED = 17                                                      # 글자 범위 표시 가운데 '변경 추적으로 지운 글'
PLAIN = {10, 24, 30, 31}                                          # 32보다 작지만 한 글자인 것: 줄바꿈, 붙임표, 묶음 빈칸, 고정폭 빈칸
PARA_END = 13
PICTURE_AT = 71                                                   # 그림 기록에서 그림의 순번이 적힌 자리


def split(data):
    """기록으로 나눈다: [[종류, 깊이, 내용], …]"""
    out, i = [], 0
    while i + 4 <= len(data):
        head, i = struct.unpack_from("<I", data, i)[0], i + 4
        size = head >> 20
        if size == 0xFFF:                                         # 긴 기록은 크기를 따로 적는다
            size, i = struct.unpack_from("<I", data, i)[0], i + 4
        out.append([head & 0x3FF, head >> 10 & 0x3FF, bytearray(data[i:i + size])])
        i += size
    return out


def join(records):
    out = []
    for kind, level, body in records:
        size = len(body)
        out.append(struct.pack("<I", kind | level << 10 | min(size, 0xFFF) << 20))
        if size >= 0xFFF:
            out.append(struct.pack("<I", size))
        out.append(bytes(body))
    return b"".join(out)


def end_of(records, k):
    """k번째 기록에 딸린 기록이 끝나는 자리"""
    return next((i for i in range(k + 1, len(records)) if records[i][1] <= records[k][1]), len(records))


def fix_style_names(records):
    """깨진 스타일 이름(한글, 영문)을 같은 길이의 빈칸으로 바꾼다. 반환: 바꾼 개수"""
    fixed = 0
    for body in (body for kind, _, body in records if kind == STYLE):
        at = 0
        for _ in range(2):
            size, at = 2 * struct.unpack_from("<H", body, at)[0], at + 2
            try:
                body[at:at + size].decode("utf-16-le")
            except UnicodeDecodeError:
                body[at:at + size] = (" " * (size // 2)).encode("utf-16-le")
                fixed += 1
            at += size
    return fixed


def own_records(records, k):
    """k번째 문단에 바로 딸린 글, 글자 모양, 줄, 글자 범위 기록의 자리"""
    own = {}
    for i in range(k + 1, end_of(records, k)):
        if records[i][1] == records[k][1] + 1 and TEXT <= records[i][0] <= RANGES:
            own.setdefault(records[i][0], i)
    return own


def put_in_front(paragraph, mark):
    """문단(기록 목록)의 맨 앞에 숨은 글자 하나를 넣고, 뒤에 오는 글자 모양·줄·범위의 위치를 하나씩 민다."""
    head, own = paragraph[0][2], own_records(paragraph, 0)
    struct.pack_into("<I", head, 0, struct.unpack_from("<I", head)[0] + 1)
    paragraph[own[TEXT]][2][:0] = chr(mark).encode("utf-16-le")
    for kind, step, places in ((SHAPES, 8, (0,)), (LINES, 36, (0,)), (RANGES, 12, (0, 4))):
        body = paragraph[own[kind]][2] if kind in own else b""
        for i in range(0, len(body) - step + 1, step):
            for at in places:
                if place := struct.unpack_from("<I", body, i + at)[0]:       # 문단의 처음(0)은 그대로 둔다
                    struct.pack_into("<I", body, i + at, place + 1)


def only_mark(paragraph, mark):
    """옮긴 문단이 있던 자리에 남기는, 숨은 글자 하나뿐인 문단"""
    kind, level, head = paragraph[0]
    own, last = own_records(paragraph, 0), struct.unpack_from("<I", head)[0] & 1 << 31
    head = bytearray(head)
    struct.pack_into("<II", head, 0, last | 2, 0)                 # 글자 수는 숨은 글자와 문단 끝, 딸린 표는 없음
    struct.pack_into("<HHH", head, 12, 1, 0, 1 if LINES in own else 0)
    text = [TEXT, level + 1, bytearray(chr(mark).encode("utf-16-le") + struct.pack("<H", PARA_END))]
    return [[kind, level, head], text] + [[k, level + 1, paragraph[own[k]][2][:size]] for k, size in ((SHAPES, 8), (LINES, 36)) if k in own]


def lift_tables_out_of_captions(records, before=0):
    """표의 설명 안에 있는 표를, 그 문단째로 바깥 표가 있는 문단의 앞(설명이 위일 때)이나 뒤로 옮긴다. 반환: 옮긴 문단 수

    before: 이 문서에서 앞서 옮긴 문단 수. 짝을 짓는 숨은 글자의 번호가 겹치지 않게 한다."""
    is_table = lambda r: r[0] == CTRL and r[2][:4] == TABLE_CTRL
    moved, k = 0, 0
    while k < len(records):
        level = records[k][1]
        inside = [i for i in range(k + 1, end_of(records, k)) if records[i][1] == level + 1] if is_table(records[k]) else []
        while inside and records[inside[0]][0] not in (LIST, TABLE):
            inside.pop(0)
        # 설명은 표의 본체보다 앞에 있는 목록이다
        if not inside or records[inside[0]][0] != LIST:
            k += 1
            continue
        caption, inner = records[inside[0]][2], []
        for i in inside[1:]:
            if records[i][0] == TABLE:
                break
            if records[i][0] == PARA and any(map(is_table, records[i:end_of(records, i)])):
                inner.append((i, end_of(records, i)))
        if not inner:
            k += 1
            continue
        host = next(i for i in range(k, -1, -1) if records[i][0] == PARA and records[i][1] == level - 1)
        above = struct.unpack_from("<I", caption, 8)[0] & 3 == 2
        place = host if above else end_of(records, host)
        block, left = [], {}                                      # left: 옮긴 문단이 있던 자리에 남길 기록
        for n, (a, b) in enumerate(inner, before + moved):
            if n >= MOVED_MAX:
                raise ValueError("설명 안의 표가 너무 많다")
            left[a] = only_mark(records[a:b], MOVED[0] + n)
            put_in_front(records[a:b], MOVED[1] + n)
            block += [[kind, depth - 2, body] for kind, depth, body in records[a:b]]
        rest = lambda a, b: [r for i, record in enumerate(records[a:b], a)
                             for r in left.get(i, [] if any(x <= i < y for x, y in inner) else [record])]
        records[:] = rest(0, place) + block + rest(place, len(records))
        moved += len(inner)
        k = host                                                  # 옮긴 표의 설명 안에도 표가 있을 수 있어 다시 본다
    return moved


def cut_deleted_text(records):
    """변경 추적으로 지운 글을 빼고, 뒤에 오는 글자 모양·줄·범위의 위치를 당긴다. 반환: (뺀 글, 탭, 표, 그림이 섞여 빼지 못한 곳의 수)

    문단의 기록은 문단, 글, 글자 모양, 줄, 글자 범위 순서로 이어진다. 문단 끝의 줄바꿈을 지운 표시는 그대로 둔다.
    """
    removed, kept, k = [], 0, 0
    while k < len(records):
        head, own = records[k], own_records(records, k) if records[k][0] == PARA else {}
        k += 1
        if TEXT not in own or RANGES not in own:
            continue
        text, marks = records[own[TEXT]][2], records[own[RANGES]][2]
        codes = struct.unpack(f"<{len(text) // 2}H", text)
        ranges = [struct.unpack_from("<III", marks, i) for i in range(0, len(marks) - 11, 12)]
        gone = set()
        for start, end, kind in ranges:
            if kind >> 24 != DELETED:
                continue
            if end >= len(codes) and codes and codes[-1] == PARA_END:
                end = len(codes) - 1
            if any(c < 32 and c not in PLAIN for c in codes[start:end]):
                kept += 1
            else:
                gone.update(range(start, end))
        if not gone:
            continue
        removed.append(bytes(b for i in sorted(gone) for b in text[2 * i:2 * i + 2]).decode("utf-16-le", "ignore"))
        moved = lambda at: at - sum(i < at for i in gone)
        text[:] = b"".join(text[2 * i:2 * i + 2] for i in range(len(codes)) if i not in gone)
        size = struct.unpack_from("<I", head[2])[0]
        struct.pack_into("<I", head[2], 0, size - len(gone))      # 맨 위 비트는 목록의 마지막 문단이라는 표시라 그대로 남는다
        if SHAPES in own:                                         # 같은 자리에 겹치면 뒤의 모양이 남은 글의 모양이다
            body = records[own[SHAPES]][2]
            shapes = {moved(at): shape for at, shape in struct.iter_unpack("<II", body)}
            body[:] = b"".join(struct.pack("<II", *s) for s in shapes.items())
            struct.pack_into("<H", head[2], 12, len(shapes))
        if LINES in own:
            body = records[own[LINES]][2]
            for i in range(0, len(body) - 35, 36):
                struct.pack_into("<I", body, i, moved(struct.unpack_from("<I", body, i)[0]))
        left = [(moved(a), moved(b), kind) for a, b, kind in ranges if moved(a) < moved(b)]
        marks[:] = b"".join(struct.pack("<III", *r) for r in left)
        struct.pack_into("<H", head[2], 14, len(left))
        if not left:
            del records[own[RANGES]]
    return "".join(removed), kept


def fix_picture_numbers(records, files):
    """그림이 가리키는 순번을 그림 파일의 번호로 바꾼다. files: 순번대로 적은 파일 번호. 반환: 바꾼 개수"""
    fixed = 0
    for body in (body for kind, _, body in records if kind == PICTURE and len(body) >= PICTURE_AT + 2):
        order = struct.unpack_from("<H", body, PICTURE_AT)[0]
        number = files[order - 1] if 0 < order <= len(files) else None
        if number and number != order:
            struct.pack_into("<H", body, PICTURE_AT, number)
            fixed += 1
    return fixed


def picture_files(records):
    """그림 파일의 번호를 순번대로. 문서 밖의 파일을 가리키는 것은 None"""
    out = []
    for body in (body for kind, _, body in records if kind == BIN_DATA):
        kind, number = struct.unpack_from("<HH", body)
        out.append(number if kind & 15 == 1 else None)
    return out


def repair(data):
    """HWP 파일 하나를 고친다. 반환: (파일 내용, 사람이 확인할 점). 그림 번호는 rhwp 에 맞춘 것뿐이라 적지 않는다."""
    if not olefile.isOleFile(io.BytesIO(data)):                  # 짧은 bytes 를 그대로 주면 파일 이름으로 읽는다
        return data, []
    try:
        return _repair(data)
    except (OSError, ValueError, IndexError, StopIteration, struct.error, zlib.error):     # 손대지 않고 rhwp 의 판단에 맡긴다
        return data, ["HWP에 고칠 곳이 있는지 확인하지 못함"]


def _repair(data):
    with olefile.OleFileIO(io.BytesIO(data), write_mode=True) as ole:
        packed = ole.openstream("FileHeader").read()[36] & 1
        unpack = lambda raw: split(zlib.decompress(raw, -15) if packed else raw)
        changed, notes = False, []

        def write(name, records):
            nonlocal changed
            new, size = join(records), ole.get_size(name)
            if packed:
                deflate = zlib.compressobj(9, zlib.DEFLATED, -15)
                new = deflate.compress(new) + deflate.flush()
            if len(new) > size:                                   # 자리의 크기는 바꿀 수 없다
                raise ValueError("고친 내용이 원래 자리보다 크다")
            ole.write_stream(name, new.ljust(size, b"\0"))
            changed = True

        info = unpack(ole.openstream("DocInfo").read())
        files = picture_files(info)
        if fixed := fix_style_names(info):
            write("DocInfo", info)
            notes.append(f"HWP를 고쳐서 읽음: 깨진 스타일 이름 {fixed}개를 비움")
        lifted, removed, kept = 0, "", 0
        for name in (name for name in ole.listdir() if name[0] == "BodyText"):
            body = unpack(ole.openstream(name).read())
            moved = lift_tables_out_of_captions(body, lifted)
            cut, stuck = cut_deleted_text(body)
            if fix_picture_numbers(body, files) or moved or cut:
                write(name, body)
            lifted, removed, kept = lifted + moved, removed + cut, kept + stuck
        if lifted:
            notes.append(f"HWP를 고쳐서 읽음: 표의 설명 안에 있던 표 {lifted}개를 밖으로 옮김")
        if letters := sum(c.isalnum() for c in removed):
            notes.append(f"HWP를 고쳐서 읽음: 변경 추적으로 지운 글 {letters}자를 뺌")
        if kept:
            notes.append(f"변경 추적으로 지웠지만 빼지 못한 곳: {kept}곳(탭, 표, 그림이 섞임)")
        return (ole.fp.getvalue() if changed else data), notes
