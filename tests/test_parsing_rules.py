"""파싱 규칙의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않는다."""
import pytest

from src.parsers.build_metadata import to_won


@pytest.mark.parametrize("text, won", [
    ("1억원", 100_000_000),
    ("3,000만원", 30_000_000),
    ("12억 3천만원", 1_230_000_000),
    ("1억 2천500만원", 125_000_000),
    ("5천500만원", 55_000_000),
    ("300백만원", 300_000_000),
    ("3.5억", 350_000_000),
    ("50,000,000원", 50_000_000),
])
def test_to_won_reads_mixed_units(text, won):
    assert to_won(text) == won
