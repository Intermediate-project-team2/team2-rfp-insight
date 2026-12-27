"""한컴 전용 기호를 글자 모양으로 알아낸다.

한글에서 만든 PDF 는 한컴 전용 기호(네모 안 숫자, 동그라미 안 '인', 겹낫표 등)를 모두 같은 글자 코드(U+F000)로 적는다.
코드는 같아도 PDF 에 담긴 글꼴에는 기호마다 외곽선이 따로 있다. 외곽선 자료의 MD5 앞 10자리를 지문으로 삼아 무슨 기호인지 정한다.
처음에는 앞뒤 글자가 같은 자리를 HWP 원본에서 찾아 정했는데, 같은 말이 되풀이되는 쪽에서 틀렸다
(007번 7쪽 '↑', 031번 3쪽 '[1]', 052번 7쪽·064번 9쪽 '[2]', 079번 56쪽 '[3]').

SHAPE: 100개 PDF 에 U+F000 으로 나온 글자의 지문 67가지를 하나씩 그림으로 그려 보고 적은 것(2026-12-17). 여기에 없는 지문은
모르는 기호로 두며, HWP 원본에서 찾는 단계(restore_spacing.fill_symbols)가 이어받는다.
"""
import hashlib
import struct

SHAPE = {h: s for s, hs in {
    "□": "c70290b568 c2ba717cb0 ab7cec9fb9",  # 119자
    "◆": "b8bba832fd 54c5138eae",  # 116자
    "◇": "074e246295",  # 2자
    "◈": "d621637c77",  # 3자
    "▸": "2139b12917 8d59c0f590",  # 63자
    "►": "a2b91071b7",  # 14자
    "➡": "ba0713245d",  # 2자
    "↑": "2f4e467500 1b2c620474",  # 6자
    "=": "4f2f977156",  # 64자
    "-": "678328dbe1",  # 6자
    "·": "a067b529b5 54f2f8e3bf",  # 12자
    "(인)": "166cb8dce5 fc8379efe8 b677f80df4 7864c70265",  # 50자
    "『": "2393335b7f ab24688af6",  # 14자
    "』": "066f8199ec 5169bda55a",  # 13자
    "「": "2c9e19f4e6",  # 3자
    "」": "87c0d953d1",  # 3자
    "“": "32d114177b 748a08acd2",  # 8자
    "”": "efcba925a5 aa74de8127",  # 8자
    "[1]": "42385aad51 cd28572bfd",  # 43자
    "[2]": "5c123ef6eb 4649194a61",  # 41자
    "[3]": "06a5f1af00 c321c9c523 14c52dd4aa",  # 33자
    "[4]": "4f0c103e29 52b9a9a6fd",  # 24자
    "[5]": "102874ffad cd150bf1a6",  # 13자
    "[6]": "b82da88eca fa7c26ec63",  # 9자
    "[7]": "e4c352721a",  # 5자
    "[8]": "28057223ba",  # 3자
    "[9]": "1715e2c6da",  # 2자
    "[가]": "3edf30f327",  # 15자
    "[나]": "3b2e6f1dac e88616adfc",  # 16자
    "[다]": "e0834ae443",  # 9자
    "[라]": "47b058edd4",  # 7자
    "[마]": "c9998681f6",  # 5자
    "[바]": "846650c70c",  # 5자
    "[사]": "48f5c40cfb",  # 3자
    "[아]": "51ba8709d2",  # 1자
    "[자]": "8e70eade8a",  # 1자
    "[차]": "c3bc8b97fb",  # 1자
    "[카]": "41ec65553d",  # 1자
    "[타]": "676e9223fc",  # 1자
    "[파]": "79fd7ac4f7",  # 1자
    "[하]": "3df44b9576",  # 1자
    "ㅝ": "30713c6db8",  # 1자
    "ㅓ": "f173af836a",  # 1자
    "": "d41d8cd98f",  # 2자
    "ㄴ": "c73fb2e295 6355cc6295",  # 2자
}.items() for h in hs.split()}


def font_tables(font):
    """글꼴 파일에 든 표의 자리 {이름: 시작}"""
    start = struct.unpack_from(">I", font, 12)[0] if font[:4] == b"ttcf" else 0
    count = struct.unpack_from(">H", font, start + 4)[0]
    return {font[start + 12 + 16 * k:start + 16 + 16 * k].decode("latin1"): struct.unpack_from(">I", font, start + 20 + 16 * k)[0]
            for k in range(count)}


def outline(font, tables, glyph, depth=0):
    """글리프의 외곽선 자료. 힌트 명령은 빼고, 다른 글리프를 모아 만든 것은 그 글리프들의 외곽선으로 푼다."""
    loca, glyf = tables["loca"], tables["glyf"]
    if struct.unpack_from(">h", font, tables["head"] + 50)[0]:
        a, b = struct.unpack_from(">II", font, loca + 4 * glyph)
    else:
        a, b = (2 * v for v in struct.unpack_from(">HH", font, loca + 2 * glyph))
    data = font[glyf + a:glyf + b]
    if len(data) < 10:
        return b""                                          # 그릴 것이 없는 글리프
    contours = struct.unpack_from(">h", data, 0)[0]
    if contours >= 0:
        at = 10 + 2 * contours
        return data[:at] + data[at + 2 + struct.unpack_from(">H", data, at)[0]:].rstrip(b"\0")
    out, at, more = data[:10], 10, True
    while more:
        flags, part = struct.unpack_from(">HH", data, at)
        size = (4 if flags & 1 else 2) + (2 if flags & 8 else 4 if flags & 0x40 else 8 if flags & 0x80 else 0)
        out += data[at + 4:at + 4 + size] + (outline(font, tables, part, depth + 1) if depth < 4 else b"")
        at += 4 + size
        more = flags & 0x20
    return out


def _font(doc, xref):
    """문서에 담긴 글꼴 (자료, 표의 자리). 외곽선을 읽을 수 없는 형식이면 None. 문서마다 한 번만 읽는다."""
    if not hasattr(doc, "_rfp_fonts"):
        doc._rfp_fonts = {}
    if xref not in doc._rfp_fonts:
        data = doc.extract_font(xref)[3]
        tables = font_tables(data) if data[:4] in (b"\0\1\0\0", b"true", b"ttcf") else {}
        doc._rfp_fonts[xref] = (data, tables) if {"glyf", "loca", "head"} <= set(tables) else None
    return doc._rfp_fonts[xref]


def symbol(page, name, code, origin):
    """쪽의 origin 에 놓인 글자(글꼴 이름 name, 글자 코드 code)가 무슨 기호인지. 그릴 것이 없는 글자는 '', 모르면 None.
    굵게 보이려고 같은 글리프를 두 번 그린 것은 하나로 보고, 다른 글리프가 겹친 것은 차례로 잇는다(옛한글 'ㅝ' + 'ㄴ')."""
    if getattr(page, "_rfp_glyphs", None) is None:
        page._rfp_glyphs = [(c[1], c[2]) for s in page.get_texttrace() for c in s["chars"] if c[0] == ord(code)]
        page._rfp_names = {}
        for f in page.get_fonts(full=True):
            page._rfp_names.setdefault(f[3].split("+")[-1].replace(" ", ""), set()).add(f[0])
    glyphs = dict.fromkeys(g for g, (x, y) in page._rfp_glyphs if abs(x - origin[0]) < 0.05 and abs(y - origin[1]) < 0.05)
    found = set()
    for xref in page._rfp_names.get(name.split("+")[-1].replace(" ", ""), ()):
        font = _font(page.parent, xref)
        if font and glyphs:
            parts = [SHAPE.get(hashlib.md5(outline(*font, g)).hexdigest()[:10]) for g in glyphs]
            found.add(None if None in parts else "".join(parts))
    return found.pop() if len(found) == 1 else None
