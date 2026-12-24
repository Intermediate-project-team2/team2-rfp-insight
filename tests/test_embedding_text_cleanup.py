"""특수기호 후처리 검사 (합성 입력)."""
from src.chunking import embedding_input as E


def test_tidy_text_keeps_header_and_table():
    text = "[R001 | 기관 | 사업 | -]\n**개요**\n" + "-" * 10 + "\n시스템 구축 및\n운영\n| 가 | 나 |"
    assert E.tidy_text(text) == "[R001 | 기관 | 사업 | -]\n개요\n\n시스템 구축 및 운영\n| 가 | 나 |"
