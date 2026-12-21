"""DB의 정수 ID와 API의 문자열 ID 변환."""

import pytest

from src.utils.ids import format_conversation_id, format_message_id, parse_conversation_id, parse_message_id


def test_format_adds_prefix():
    assert format_conversation_id(7) == "c_7"
    assert format_message_id(102) == "m_102"


def test_parse_returns_the_number():
    assert parse_conversation_id("c_7") == 7
    assert parse_message_id("m_102") == 102


@pytest.mark.parametrize("value", ["", "7", "c_", "c_0", "c_07", "c_-1", "c_1.5", "c_abc", "m_7", "C_7", " c_7", "c_7 ", "c_７"])
def test_parse_conversation_id_returns_none_for_wrong_format(value):
    assert parse_conversation_id(value) is None


@pytest.mark.parametrize("value", ["", "102", "m_", "m_0", "m_0102", "c_102", "m_abc", "m_1\n"])
def test_parse_message_id_returns_none_for_wrong_format(value):
    assert parse_message_id(value) is None


def test_parse_returns_none_for_number_larger_than_bigint():
    # DB의 BIGINT에 넣을 수 없는 값은 없는 ID로 본다.
    assert parse_conversation_id("c_9223372036854775807") == 9223372036854775807
    assert parse_conversation_id("c_9223372036854775808") is None
