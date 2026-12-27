"""그림이 표인지 본다. 선으로 둘러싸인 칸을 찾아 서로 맞닿아 있는지 센다. 글자는 picture_model.py 가 읽는다."""
import cv2
import numpy as np


def table_cells(image):
    """그림에서 선으로 둘러싸인 칸을 찾는다. 반환: 이어진 선 덩어리마다 [(왼쪽, 위, 오른쪽, 아래)] (0~1)"""
    gray = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
    scale = 1600 / max(gray.shape)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    height, width = gray.shape
    groups = []
    for page in (255 - gray, gray):                               # 어두운 선, 그리고 색칠한 칸 사이의 밝은 선
        ink = cv2.adaptiveThreshold(page, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -1)
        across = cv2.morphologyEx(cv2.dilate(ink, np.ones((3, 1))), cv2.MORPH_OPEN, np.ones((1, 60)))
        down = cv2.morphologyEx(cv2.dilate(ink, np.ones((1, 3))), cv2.MORPH_OPEN, np.ones((40, 1)))
        count, label, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(across | down, np.ones((5, 5))), connectivity=8)
        for n in range(1, count):
            x, y, w, h, _ = stats[n]
            if w < width * 0.4 or h < max(height * 0.12, 80):
                continue
            holes = np.where(label[y : y + h, x : x + w] == n, 0, 255).astype(np.uint8)
            holes[:10], holes[-10:], holes[:, :10], holes[:, -10:] = 0, 0, 0, 0   # 바깥 테두리가 없는 표도 가장자리에서 칸을 닫는다
            cells = [((x + a) / width, (y + b) / height, (x + a + cw) / width, (y + b + ch) / height)
                     for a, b, cw, ch, area in cv2.connectedComponentsWithStats(holes, connectivity=4)[2][1:]
                     if cw >= 36 and ch >= 20 and area >= 0.85 * cw * ch]   # 네모난 칸만. 글자 속 빈 곳은 작아서 빠진다
            if len(cells) >= 4:
                groups.append(cells)
    return groups


def touching(cells, size):
    """옆 칸, 위아래 칸과 선 하나를 사이에 두고 맞닿은 칸의 번호. 구성도의 네모들은 서로 떨어져 있어 걸러진다"""
    near = [16 / 1600 * max(size) / side for side in size]
    def beside(a, b, k):                                          # k=0이면 좌우, 1이면 위아래로 맞닿았는지
        other = 1 - k
        shared = min(a[other + 2], b[other + 2]) - max(a[other], b[other])
        return min(abs(a[k] - b[k + 2]), abs(a[k + 2] - b[k])) <= near[k] and shared > 0.5 * min(a[other + 2] - a[other], b[other + 2] - b[other])
    return [i for i, a in enumerate(cells) if all(any(beside(a, b, k) for j, b in enumerate(cells) if j != i) for k in (0, 1))]


def largest_table(image):
    """맞닿은 칸이 가장 많은 덩어리. 반환: (맞닿은 칸의 수, 그 칸들이 그림에서 차지하는 넓이 0~1)"""
    best = (0, 0.0)
    for cells in table_cells(image):
        used = [cells[i] for i in touching(cells, image.size)]
        best = max(best, (len(used), sum((c[2] - c[0]) * (c[3] - c[1]) for c in used)))
    return best


def above_table(image):
    """표의 첫 칸보다 위에 있는 부분. 글자가 잘리지 않게 표 바로 위의 빈 줄에서 자른다.
    표가 없거나, 빈 줄이 없거나(제목이 표와 같은 테두리 안에 있다), 비어 있으면 None"""
    top = int(min((c[1] for cells in table_cells(image) for c in cells), default=0) * image.height)
    if top < 12:
        return None
    gray = np.array(image.convert("L")).astype(int)[:top]
    ink = (np.abs(gray - np.median(gray)) > 60).mean(axis=1)
    start = max(0, top - int(0.04 * image.height))
    blank = np.flatnonzero(ink[start:] < 0.002)
    if not len(blank):
        return None
    bottom = start + int(blank[-1])
    return image.crop((0, 0, image.width, bottom)) if bottom >= 12 and ink[:bottom].mean() > 0.002 else None
