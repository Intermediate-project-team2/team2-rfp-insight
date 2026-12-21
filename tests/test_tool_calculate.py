"""계산 도구(src/agents/tools/calculate.py). LLM이 직접 계산하지 않게 한다."""

import pytest

from src.agents.tools.calculate import calculate, days_between


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("15 + 5 - 2.5", "17.5"),
        ("480000000 - 350000000", "130000000"),
        ("(350000000 + 480000000) / 2", "415000000.0"),
        ("2 * (3 + 4)", "14"),
        ("-5 + 2", "-3"),
    ],
)
def test_arithmetic_is_calculated(expression, result):
    assert calculate.invoke({"expression": expression}) == result


@pytest.mark.parametrize(
    "expression",
    ["2 ** 10", "__import__('os').system('ls')", "budget + 1", "True + 1", "'a' * 3", "1 if 2 else 3", "", "1 +"],
)
def test_anything_but_numbers_and_four_operations_is_refused_with_a_hint(expression):
    result = calculate.invoke({"expression": expression})
    assert result.startswith("계산 오류")
    assert "숫자와 사칙연산" in result


def test_division_by_zero_is_reported_not_raised():
    assert calculate.invoke({"expression": "1 / 0"}).startswith("계산 오류")


def test_days_between_counts_from_start_to_end():
    assert days_between.invoke({"start_date": "2026-12-19", "end_date": "2027-01-05"}) == "17일"
    assert days_between.invoke({"start_date": "2027-01-05", "end_date": "2027-01-05"}) == "0일"


def test_days_between_is_negative_when_end_is_earlier():
    assert days_between.invoke({"start_date": "2027-01-05", "end_date": "2026-12-19"}) == "-17일"


@pytest.mark.parametrize("value", ["2027년 1월 5일", "2027-13-01", "내일", ""])
def test_days_between_refuses_other_date_formats_with_a_hint(value):
    result = days_between.invoke({"start_date": "2026-12-19", "end_date": value})
    assert result.startswith("계산 오류")
    assert "YYYY-MM-DD" in result
