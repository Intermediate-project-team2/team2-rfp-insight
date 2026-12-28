"""격자를 글로 적는다: 저장용 HTML 표(table_html)와 검색에 쓰이는 본문용 표 글자(table_markdown).

둘 다 같은 격자(table_grid.py)에서 만들어 HTML 표와 본문의 표가 서로 다르지 않게 한다.
"""
import html as H
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from table_cell_text import line_places, reflow_cell  # noqa: E402
from table_grid import NESTED  # noqa: E402

FILL_MAX = 30   # 합쳐진 칸의 값을 빈 자리에 채워 넣는 최대 글자 수 (짧은 분류명만)


def table_html(g):
    """격자를 HTML 표로. 글자도 선도 없는 빈 자리 역시 <td></td> 로 적는다 (빼면 그 뒤 칸이 왼쪽 열로 밀린다)."""
    nr, nc, place, texts = g
    covered = set()
    rows = []
    for r in range(nr):
        tds = []
        for c in range(nc):
            if (r, c) in covered:
                continue
            if (r, c) in place:
                rs, cs, t = place[(r, c)]
                for rr in range(r, r + rs):
                    for cc in range(c, c + cs):
                        if (rr, cc) != (r, c):
                            covered.add((rr, cc))
                attrs = (f' rowspan="{rs}"' if rs > 1 else "") + (f' colspan="{cs}"' if cs > 1 else "")
                tds.append(f"<td{attrs}>{H.escape(t).replace(chr(10), '<br>')}</td>")
            else:
                tds.append("<td></td>")
        rows.append("<tr>" + "".join(tds) + "</tr>")
    flat = " ".join(t for t in texts if t)
    return "<table>" + "".join(rows) + "</table>", nr, nc, flat


def table_markdown(page, g):
    """검색에 쓰이는 본문용 표 글자. HTML 표와 같은 격자에서 만든다.
    합쳐진 칸: 짧은 분류명(30자 이하)은 덮은 칸마다 채우고, 긴 글은 첫 칸에만 둔다. 셀 안 줄바꿈은 <br>."""
    nr, nc, place, _ = g
    grid = [["" for _ in range(nc)] for _ in range(nr)]
    places = line_places(page)
    for (r0, c0), (rs, cs, t) in place.items():
        t = "<br>".join(reflow_cell(t, *places)).replace("|", "/")
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                grid[rr][cc] = t if ((rr, cc) == (r0, c0) or (len(t.replace("<br>", "")) <= FILL_MAX and NESTED not in t)) else ""
    # 새 글이 하나도 시작하지 않는 줄(빈 칸뿐이거나, 위에서 내려온 분류명만 되풀이되는 줄)은 적지 않는다. HTML 에는 그대로 있다
    fresh = {r0 for (r0, _), (_, _, t) in place.items() if t.strip()}
    return "\n".join("| " + " | ".join(row) + " |" for r, row in enumerate(grid) if r in fresh)
