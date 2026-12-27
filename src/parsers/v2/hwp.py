"""HWP, HWPX 읽기.

본문과 표는 rhwp 가 만든 HWPX 에서 가져온다. 1.1., 가., ○ 같은 자동 번호와 글머리표는 파일에 글자로 저장되지 않으므로,
rhwp 가 그린 쪽 화면인 SVG 에서 찾아 문단 앞에 붙인다. 쪽번호도 rhwp 가 계산한 값이라 한컴 PDF 와 다를 수 있다.
"""
import contextlib
import html
import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from bisect import bisect_left, bisect_right
from collections import Counter

import rhwp

from .hwp_repair import repair
from .schedule import grid_of, read_schedule
from .text import PICTURE, SYMBOLS, squash

BAD_XML = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]|&#(?:[0-8]|1[124-9]|2\d|3[01]|x0*(?:[0-8bcBCefEF]|1[0-9a-fA-F]));")   # XML에 쓸 수 없는 제어 문자
tag = lambda e: e.tag.rsplit("}", 1)[-1]


@contextlib.contextmanager
def quiet():
    """rhwp가 터미널에 직접 찍는 배치 경고를 숨긴다."""
    saved, null = os.dup(2), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 2)
    try:
        yield
    finally:
        os.dup2(saved, 2)
        os.close(saved)
        os.close(null)


class Screen:
    """SVG(rhwp가 그린 쪽 화면)의 글자. 문단이 있는 쪽과, 문단 앞에 자동으로 붙은 번호를 찾는다."""

    def __init__(self, svgs):
        chars, self.page_starts = [], []
        for svg in svgs:
            self.page_starts.append(len(chars))
            last = None
            for attrs, body in re.findall(r"<text([^>]*)>(.*?)</text>", svg, re.S):
                size = float(re.search(r'font-size="([\d.]+)"', attrs)[1])
                # 글자 폭(장평)을 바꾼 글자는 좌표가 translate(x,y)에 있다
                spot = re.search(r'translate\(([-\d.]+),\s*([-\d.]+)\)', attrs) or re.search(r'\bx="([-\d.]+)" y="([-\d.]+)"', attrs)
                x, y = float(spot[1]), float(spot[2])
                if last and (abs(y - last[1]) > size * 0.5 or x < last[0]):
                    chars.append("\n")
                chars += html.unescape(re.sub(r"<[^>]+>", "", body))
                last = (x, y)
            chars.append("\n")
        self.text = "".join(chars)
        keep = [i for i, c in enumerate(self.text) if c.isalnum()]
        self.key, self.where = "".join(self.text[i] for i in keep), keep

    def locate(self, blocks):
        """본문 순서대로 놓인 글마다 쪽을 적고, 자동 번호가 붙는 문단에는 번호를 붙인다."""
        keys = ["".join(c for c in b["text"] if c.isalnum())[:24] for b in blocks]
        # 1) 문서 전체에서 한 번만 나오는 글을 기준점으로 삼는다. 순서가 어긋난 것은 버린다.
        count, points = Counter(keys), []
        for i, k in enumerate(keys):
            if len(k) >= 10 and count[k] == 1 and (at := self.key.find(k)) >= 0 and self.key.find(k, at + 1) < 0:
                points.append((i, at))
        tails, back = [], {}
        for p in points:
            j = bisect_left([t[1] for t in tails], p[1])
            back[p] = tails[j - 1] if j else None
            tails[j : j + 1] = [p]
        anchor, p = {}, tails[-1] if tails else None
        while p:
            anchor[p[0]], p = p[1], back[p]
        # 2) 나머지는 앞뒤 기준점 사이에서 찾는다.
        after, following = len(self.key), []
        for i in reversed(range(len(blocks))):
            after = anchor.get(i, after)
            following.append(after)
        pos, page = 0, 1
        for i, (b, k, end) in enumerate(zip(blocks, keys, reversed(following))):
            at = anchor.get(i, -1)
            if at < 0 and len(k) >= (1 if b["numbered"] else 4):
                spots = [m.start() for m in re.finditer(re.escape(k), self.key[max(0, pos - 600) : end + 600])]
                spots = sorted((x + max(0, pos - 600) for x in spots), key=lambda x: (x < pos, abs(x - pos)))
                if b["numbered"]:
                    spots = [x for x in spots[:40] if self.marker(x, b["text"])] or spots
                at = spots[0] if spots else -1
            elif at < 0 and len(k) >= 2:                          # "목차", "서식1"처럼 짧은 글은 한 줄 전체가 같은 곳만 찾는다
                at = next((m.start() for m in re.finditer(re.escape(k), self.key[pos : end])
                           if self.alone(pos + m.start(), len(k))), -1)
                at += pos if at >= 0 else 0
            if at >= 0:
                page = bisect_right(self.page_starts, self.where[at])
                if b["numbered"] and (mark := self.marker(at, b["text"])):
                    b["text"], b["numbered"] = f"{mark} {b['text']}", False
                pos = max(pos, at + len(k)) if at <= end else pos
            b["page"], b["found"] = page, at >= 0

    def alone(self, at, size):
        """그 자리의 글이 SVG에서 한 줄을 혼자 차지하는지"""
        first, last = self.where[at], self.where[at + size - 1]
        before = self.text[self.text.rfind("\n", 0, first) + 1 : first]
        stop = self.text.find("\n", last)
        after = self.text[last + 1 : stop if stop >= 0 else None]
        return not any(c.isalnum() for c in before + after)

    def marker(self, at, text):
        """SVG의 그 줄에서 글보다 앞에 있는 부분"""
        at = self.where[at]
        line = self.text[self.text.rfind("\n", 0, at) + 1 : at]
        lead = squash(text[: next((i for i, c in enumerate(text) if c.isalnum()), 0)])
        line = squash(line)[: len(squash(line)) - len(lead)].translate({0x26AA: "○"})
        if not line:
            return ""
        if len(line) > 1 and not line[-1].isalnum() and line[-1] not in ".,)]>":   # 옆 칸 글이 함께 잡힌 글머리표
            return line[-1]
        if len(line) <= 12 and len(re.findall(r"[^\W\d_]", line)) <= 3:   # 1.1. / 제1장 / 가) / • 등
            return line
        return ""


class HwpReader:
    def __init__(self, path):
        with open(path, "rb") as file:
            data, self.repairs = repair(file.read())
        with quiet():
            doc = rhwp.Document.from_bytes(data)
            data = data if zipfile.is_zipfile(path) else doc.to_hwpx_bytes()
            self.screen = Screen(doc.render_all_svg())
        self.page_count, self.margins, self.texts = doc.page_count, [], []
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            header = ET.fromstring(BAD_XML.sub(b"", z.read("Contents/header.xml")))
            names = sorted((n for n in z.namelist() if re.search(r"section\d+\.xml$", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
            sections = [ET.fromstring(BAD_XML.sub(b"", z.read(n))) for n in names]
            files = {e.get("id"): e.get("href") for e in ET.fromstring(z.read("Contents/content.hpf")).iter() if tag(e) == "item"}
            self.images = {k: z.read(v) for k, v in files.items() if v in z.namelist() and "BinData" in v}
        self.fills = {}                                           # 칸 테두리/배경 번호 → 배경색 (일정표의 막대를 찾는 데 쓴다)
        for border in (e for e in header.iter() if tag(e) == "borderFill"):
            color = next((c.get("faceColor") for c in border.iter() if tag(c) == "winBrush"), None)
            self.fills[border.get("id")] = None if color in (None, "none", "#FFFFFF") else color
        self.pictures = []                                        # 본문의 그림: (그림 파일 번호, 잘라낸 범위)
        # 자동 번호나 글머리표가 붙는 문단 모양
        self.numbered = {p.get("id") for p in header.iter() if tag(p) == "paraPr"
                         for h in p.iter() if tag(h) == "heading" and h.get("type") != "NONE"}
        self.raw = "".join(self.text_of(t) for s in sections for t in s.iter() if tag(t) in ("t", "script"))
        blocks = [b for s in sections for b in self.read(s)]
        self.screen.locate(self.texts)
        self.unmarked = sum(t["numbered"] for t in self.texts)    # 번호를 찾지 못한 문단 수
        self.blocks, self.margins = [finish(b) for b in blocks], [finish(b) for b in self.margins]

    def picture(self, number):
        """그림 파일과, 그 가운데 문서에 보이는 범위. 범위는 픽셀마다 75로 적혀 있다"""
        name, clip = self.pictures[number]
        data = self.images.get(name)
        if not data or not clip:
            return data, None
        from PIL import Image
        try:
            width, height = Image.open(io.BytesIO(data)).size
        except Exception:
            return data, None
        x0, y0, x1, y1 = (int(clip.get(k, 0)) / 75 for k in ("left", "top", "right", "bottom"))
        inside = 0 <= x0 < x1 <= width * 1.02 and 0 <= y0 < y1 <= height * 1.02
        # 오른쪽과 아래가 함께 모자라기만 하면 잘라낸 것이 아니라 그림을 바꿔 넣은 것일 수 있어 전체를 읽는다
        sure = x0 > 0 or y0 > 0 or x1 >= width * 0.98 or y1 >= height * 0.98
        return data, (int(x0), int(y0), min(round(x1), width), min(round(y1), height)) if inside and sure else None

    @staticmethod
    def text_of(t):
        """글 한 토막. 탭, 줄바꿈 같은 표시를 글자로 바꾼다."""
        special = {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
        return (t.text or "") + "".join(special.get(tag(c), c.text or "") + (c.tail or "") for c in t)

    def read(self, parent):
        return [b for p in parent if tag(p) == "p" for b in self.paragraph(p)]

    def paragraph(self, p):
        out, notes, line = [], [], ""
        numbered = p.get("paraPrIDRef") in self.numbered

        def flush():
            nonlocal line
            if line.strip():
                out.append({"type": "text", "text": line.strip().translate(SYMBOLS), "numbered": numbered and not out})
                self.texts.append(out[-1])
            line = ""

        def walk(e):
            nonlocal line
            name = tag(e)
            if name in ("t", "script"):
                line += self.text_of(e)
            elif name == "autoNum":
                line += e.get("num", "")
            elif name == "tbl":
                flush()
                out.extend(self.table(e))
            elif name in ("footNote", "endNote"):
                n = e.get("number", "")
                body = " ".join(b["text"] for s in e for b in self.read(s) if b["type"] == "text")
                line += f"[각주 {n}]"
                notes.append({"type": "text", "text": f"[각주 {n}] " + body.removeprefix(n).strip(), "numbered": False})
            elif name in ("header", "footer", "masterPage"):
                self.margins += [b for s in e for b in self.read(s)]
            elif name in ("drawText", "caption"):                 # 글상자, 그림 설명
                flush()
                out.extend(b for s in e for b in self.read(s))
            elif name == "pic":
                flush()
                out.append({"type": "image", "picture": len(self.pictures)})
                part = {tag(c): c.attrib for c in e}
                self.pictures.append((part.get("img", {}).get("binaryItemIDRef"), part.get("imgClip")))
                for child in e:
                    walk(child)
            elif name not in ("linesegarray", "hiddenComment", "shapeComment", "parameters"):
                for child in e:
                    walk(child)

        for child in p:
            walk(child)
        flush()
        out += notes
        self.texts += notes
        return out

    def table(self, e):
        out, cells = [], []
        for child in e:
            if tag(child) == "caption":
                out += [b for s in child for b in self.read(s)]
        for tc in (tc for tr in e if tag(tr) == "tr" for tc in tr if tag(tc) == "tc"):
            part = {tag(c): c for c in tc}
            at, span = part["cellAddr"], part["cellSpan"]
            cells.append((int(at.get("rowAddr")), int(at.get("colAddr")), int(span.get("rowSpan")), int(span.get("colSpan")),
                          self.read(part["subList"]) if "subList" in part else [], self.fills.get(tc.get("borderFillIDRef"))))
        if not cells:
            return out
        if len(cells) == 1:                                       # 칸이 하나뿐인 표는 글상자다
            return out + cells[0][4]
        return out + [{"type": "table", "cells": cells}]


def cell_text(block):
    """칸 안의 내용. 칸 안의 표는 한 행을 한 줄로 쓴다. 이 글은 목차와 서식을 가려낼 때 쓰고, 그 뒤에 표를 따로 뺀다(inner_table.py)."""
    if block["type"] == "text":
        return block["text"]
    if block["type"] == "image":
        return "[그림]" + chr(PICTURE + block["picture"])
    return "\n".join(" | ".join(c.replace("\n", " ") for c in row if c) for row in finish(block)["rows"] if any(row))


def texts_in(block):
    if block["type"] == "table":
        return [t for c in block["cells"] for b in c[4] for t in texts_in(b)]
    return [block] if block["type"] == "text" else []


def finish(block):
    """쪽과 번호를 찾은 뒤 최종 모양으로 정리한다."""
    if block["type"] == "text":
        return {"type": "text", "pages": [block["page"]], "text": block["text"]}
    if block["type"] == "image":
        return {"type": "image", "pages": [], "picture": block["picture"]}
    cells = block["cells"]
    rows = [[""] * max(c[1] + c[3] for c in cells) for _ in range(max(c[0] + c[2] for c in cells))]
    inner = []                                                    # 표가 든 칸: (행, 열, 칸의 내용을 차례로. 표는 표 그대로)
    for r, c, _, _, content, _ in cells:
        rows[r][c] = "\n".join(filter(None, map(cell_text, content)))
        pieces = [finish(b) if b["type"] == "table" and cell_text(b) else cell_text(b) for b in content]
        if any(isinstance(p, dict) for p in pieces):
            inner.append((r, c, pieces))
    texts = texts_in(block)
    pages = [t["page"] for t in texts if t["found"]] or [t["page"] for t in texts]
    table = {"type": "table", "pages": sorted({min(pages), max(pages)}) if pages else [], "rows": rows,
             "merged": [list(c[:4]) for c in cells if c[2] > 1 or c[3] > 1]} | ({"inner": inner} if inner else {})
    schedule = read_schedule(grid_of([(*c[:4], rows[c[0]][c[1]], c[5]) for c in cells], len(rows), len(rows[0])))
    return table if schedule is None else table | {"schedule": schedule}
