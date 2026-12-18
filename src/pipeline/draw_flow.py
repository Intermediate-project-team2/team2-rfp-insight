"""파이프라인 흐름도(피드백 루프)를 PNG 로 그린다. 사용: python -I -X utf8 src/pipeline/draw_flow.py [출력 경로]
출력 기본값: docs/pipeline/pipeline_flow.png (없으면 improvement/pipeline_flow.png)"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

for name in ("Malgun Gothic", "NanumGothic", "AppleGothic"):
    if any(f.name == name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = name
        break
plt.rcParams["axes.unicode_minus"] = False

root = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else (root / "docs" / "pipeline" if (root / "docs").exists() else root / "improvement") / "pipeline_flow.png"
out.parent.mkdir(parents=True, exist_ok=True)

fig, ax = plt.subplots(figsize=(15, 6.6))
ax.set_xlim(-1.2, 15.4)
ax.set_ylim(0.9, 7.2)
ax.axis("off")
BLUE, GREEN, GRAY, RED = "#dbeafe", "#dcfce7", "#f3f4f6", "#fee2e2"
H = 0.8
NODES = {"src": (0.0, 5.0, "HWP·PDF 원본", GRAY, 2.0), "parse": (2.6, 5.0, "파싱", BLUE, 2.0), "pval": (5.2, 5.0, "파싱 품질 검증", BLUE, 2.0),
         "chunk": (7.8, 5.0, "청킹", BLUE, 2.0), "cval": (10.4, 5.0, "청킹 품질 검증", BLUE, 2.0), "why": (13.0, 5.0, "오류 원인 분석", RED, 2.4),
         "meta": (5.2, 2.4, "메타데이터 수정", BLUE, 2.0), "vfix": (10.4, 3.6, "검증 로직 수정", BLUE, 2.0),
         "final": (13.0, 6.5, "최종 산출물 확정", GREEN, 2.4), "hand": (10.4, 6.5, "임베딩 담당자 인계", GREEN, 2.4)}
for x, y, t, c, w in NODES.values():
    ax.add_patch(FancyBboxPatch((x - w / 2, y - H / 2), w, H, boxstyle="round,pad=0.02,rounding_size=0.12", fc=c, ec="#6b7280", lw=1, zorder=3))
    ax.text(x, y, t, ha="center", va="center", fontsize=11, zorder=4)


def route(points, color, label=None, label_at=0, dashed=False):
    """꺾은선 하나. 마지막 구간에 화살표 머리. label_at: 몇 번째 구간의 가운데에 글을 얹을지."""
    xs, ys = zip(*points)
    ax.plot(xs[:-1] + (xs[-1],), ys[:-1] + (ys[-1],), color=color, lw=1.3, zorder=1, ls="--" if dashed else "-", solid_capstyle="butt")
    ax.annotate("", xy=points[-1], xytext=points[-2], arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3), zorder=2)
    if label:
        (x1, y1), (x2, y2) = points[label_at], points[label_at + 1]
        ax.text((x1 + x2) / 2, (y1 + y2) / 2, label, ha="center", va="center", fontsize=9.5, color=color, zorder=5,
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=color, lw=0.8))


GREY = "#374151"
for a, b in (("src", "parse"), ("parse", "pval"), ("pval", "chunk"), ("chunk", "cval"), ("cval", "why")):
    (x1, y1, _, _, w1), (x2, y2, _, _, w2) = NODES[a], NODES[b]
    route([(x1 + w1 / 2, y1), (x2 - w2 / 2, y2)], GREY)
bot = 5.0 - H / 2
route([(13.3, bot), (13.3, 1.8), (2.6, 1.8), (2.6, 5.0 - H / 2)], "#b91c1c", "파싱 오류: 파싱 소스 코드를 고친 뒤 다시", 1)
route([(12.5, bot), (12.5, 3.0), (7.8, 3.0), (7.8, 5.0 - H / 2)], "#b91c1c", "청킹 오류: 청킹 소스 코드를 고친 뒤 다시", 1)
route([(12.9, bot), (12.9, 2.4), (6.2, 2.4)], "#b45309", "메타데이터 오류", 1)
route([(5.2, 2.4 + H / 2), (5.2, 5.0 - H / 2)], "#b45309", "수정 뒤 파싱 검증으로", 0)
route([(12.1, bot), (12.1, 3.6), (11.4, 3.6)], "#6d28d9")
ax.text(12.35, 3.95, "검증 코드 오류", fontsize=9.5, color="#6d28d9", ha="left", va="bottom", bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#6d28d9", lw=0.8), zorder=5)
route([(10.4, 3.6 + H / 2), (10.4, 5.0 - H / 2)], "#6d28d9", "수정 뒤 청킹 검증으로", 0)
route([(13.0, 5.0 + H / 2), (13.0, 6.5 - H / 2)], "#15803d", "검증 통과", 0)
route([(13.0 - 1.2, 6.5), (10.4 + 1.2, 6.5)], "#15803d")
ax.text(-1.0, 1.05, "파싱 오류를 고치면 파싱 → 파싱 검증 → 메타데이터 검증 → 청킹 → 청킹 검증을 처음부터 다시 돌린다(청크 번호·원문 위치·표 ID가 달라질 수 있음).", fontsize=9.5, color=GREY)
fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
print("저장:", out.name)
