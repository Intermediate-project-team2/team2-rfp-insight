"""그림의 글을 읽는 모델(PaddleOCR-VL 1.6). 이 컴퓨터에서만 돌고 문서를 밖으로 보내지 않는다.

처음 한 번 Hugging Face 에서 모델(약 1.9GB)을 내려받는다. 설치: python -m pip install -r requirements-data.txt
"""
import re

from .pictures import above_table

NAME, REVISION = "PaddlePaddle/PaddleOCR-VL-1.6", "806a2faf97cd343d5b5072a34f38bcb8dc3fe2be"
TABLE, TEXT = "Table Recognition:", "OCR:"                        # 모델이 정해 둔 지시문. 표 읽기, 글 읽기
LONGEST = 4096                                                    # 여기까지 쓰고도 끝나지 않으면 같은 글을 되풀이한 것이다
CELL = re.compile(r"<(fcel|ecel|lcel|ucel|xcel|nl)>")
SMALL = re.compile(r"[_^]\{+([^{}]*)\}+")                         # 위첨자와 아래첨자: ^{{*}} -> *
FORMULA = re.compile(r"\\[a-zA-Z]+\{([^{}]*)\}")                     # 글자에 붙은 수식 표시: \text{가} -> 가
CIRCLED = re.compile(r"\$?\\textcircled\{(\d{1,2})\}\$?")


class Model:
    def __init__(self):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        def load(kind, **options):
            try:
                return kind.from_pretrained(NAME, revision=REVISION, local_files_only=True, **options)
            except OSError:                                       # 아직 받지 않았을 때만 인터넷에 접속한다
                return kind.from_pretrained(NAME, revision=REVISION, **options)

        self.torch = torch
        self.device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        self.model = load(AutoModelForImageTextToText, dtype=torch.bfloat16).to(self.device).eval()
        self.processor = load(AutoProcessor)

    def ask(self, image, task):
        """반환: (모델이 쓴 글, 끝까지 썼는지)"""
        from PIL import Image
        if max(image.size) < 1600:                                # 작은 그림은 키워야 잘 읽힌다
            image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
        content = [{"type": "image", "image": image}, {"type": "text", "text": task}]
        asked = self.processor.apply_chat_template([{"role": "user", "content": content}], add_generation_prompt=True, tokenize=True,
                                                   return_dict=True, return_tensors="pt").to(self.device)
        with self.torch.inference_mode():
            wrote = self.model.generate(**asked, max_new_tokens=LONGEST, do_sample=False, use_cache=True)[0][asked["input_ids"].shape[-1]:]
        return self.processor.decode(wrote, skip_special_tokens=True), len(wrote) < LONGEST


def read(model, image):
    """반환: (모델이 쓴 글, 읽은 방법). 표 읽기가 끝나지 않으면 글 읽기로 다시 읽고, 그래도 끝나지 않으면 (None, '못 읽음').
    칸을 찾지 못한 그림도 비뚤게 스캔한 서식일 때가 많고, 글 읽기는 ■ 를 □ 로 잘못 읽기도 해서 늘 표 읽기를 먼저 한다."""
    for task, how in ((TABLE, "표"), (TEXT, "글")):
        text, ended = model.ask(image, task)
        if ended:
            return (title_of(model, image, text) if task == TABLE else "") + text, how
    return None, "못 읽음"


def title_of(model, image, table):
    """표 위에 적힌 제목. 표 읽기는 표 밖의 제목을 빠뜨리기도 해서 그 부분만 따로 읽고, 표의 글에 이미 있는 줄은 뺀다."""
    part = above_table(image)
    if part is None:
        return ""
    text, ended = model.ask(part, TEXT)
    letters = lambda s: "".join(c for c in s if c.isalnum())
    have = letters(CELL.sub("", table))
    return "".join(line.strip() + "\n" for line in text.split("\n") if ended and len(letters(line)) >= 2 and letters(line) not in have)


def lines_of(text):
    """모델이 쓴 글을 한 행이 한 줄인 글로 바꾼다. 칸은 ' | '로 나눈다.
    왼쪽이나 위의 칸과 합친 칸은 열이 밀리지 않게 빈칸으로 둔다. 모델은 ■ 를 ☒ 로 적기도 하는데, 아니라는 뜻으로 읽히지 않게 ■ 로 바꾼다."""
    text = CIRCLED.sub(lambda m: chr(ord("①") + int(m[1]) - 1) if 1 <= int(m[1]) <= 20 else m[1], text).replace("☒", "■")
    text = SMALL.sub(r"\1", text.replace("\\(", "").replace("\\)", ""))
    while FORMULA.search(text):
        text = FORMULA.sub(r"\1", text)
    clean = lambda s: " ".join(s.replace("\\n", " ").split())
    first, *parts = CELL.split(text)                              # 표 앞의 글은 줄을 그대로 둔다
    rows = [[line] for line in map(clean, first.split("\n")) if line] + [[]]
    for mark, inside in zip(parts[::2], parts[1::2]):
        if mark == "nl":
            rows.append([clean(inside)] if clean(inside) else [])
        else:
            rows[-1].append(clean(inside))
    return "\n".join(" | ".join(row).rstrip(" |") for row in rows if any(row))
