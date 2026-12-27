"""V2 파서가 함께 쓰는 글 처리: 글꼴 전용 기호, 공백, 칸 안의 그림 표시."""
import re

# 글꼴 전용 기호(사용자 정의 영역)를 보통 글자로 바꾼다.
SYMBOLS = {0xAD: "-", 0xF046: "☞", 0xF06C: "●", 0xF06E: "■", 0xF06F: "□", 0xF075: "◆", 0xF076: "❖", 0xF077: "⬥",
           0xF09E: "·", 0xF09F: "•", 0xF0A0: "·", 0xF0A1: "○", 0xF0A7: "▪", 0xF0D8: "➢", 0xF0E0: "→", 0xF0E8: "➔",
           0xF0F0: "⇨", 0xF0FC: "✔", 0xF0FE: "☑", 0xF02EF: "·", 0xF0854: "『", 0xF0855: "』", 0xF53A: "한"}
SYMBOLS |= {0xF08C + i: chr(0x2776 + i) for i in range(10)}      # 검은 원 숫자 ❶
SYMBOLS |= {0xF02B1 + i: str(i + 1) for i in range(9)}           # 네모 숫자
squash = lambda s: re.sub(r"\s+", "", s or "")
PICTURE = 0x100000                                               # 칸 안의 그림은 "[그림]" 뒤에 이 번호부터 시작하는 숨은 글자를 붙여 구별한다
PICTURE_MARK = re.compile(r"\[그림\]([\U00100000-\U0010FFFD])")

# 표의 설명(캡션)에서 옮긴 표(hwp_repair.py)는 같은 번호의 숨은 글자를 두 곳에 넣어 짝을 짓는다: 표가 있던 자리와, 옮긴 표의 바로 앞
MOVED, MOVED_MAX = (0xEE00, 0xEE80), 128
MOVED_FROM, MOVED_TABLE = re.compile("([\uee00-\uee7f])"), re.compile("([\uee80-\ueeff])")


def text_of_block(block):
    return PICTURE_MARK.sub("[그림]", block.get("text", "") + " ".join(cell for row in block.get("rows", []) for cell in row if cell))
