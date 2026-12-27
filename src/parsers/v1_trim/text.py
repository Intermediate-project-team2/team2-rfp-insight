"""목차, 서식, 그림 코드가 함께 쓰는 글 처리: 공백, 칸 안의 그림 표시."""
import re

squash = lambda s: re.sub(r"\s+", "", s or "")
PICTURE = 0x100000                                               # 칸 안의 그림은 "[그림]" 뒤에 이 번호부터 시작하는 숨은 글자를 붙여 구별한다
PICTURE_MARK = re.compile(r"\[그림\]([\U00100000-\U0010FFFD])")


def text_of_block(block):
    return PICTURE_MARK.sub("[그림]", block.get("text", "") + " ".join(cell for row in block.get("rows", []) for cell in row if cell))
