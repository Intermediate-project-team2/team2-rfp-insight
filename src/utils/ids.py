"""DB의 정수 ID와 API의 문자열 ID(c_7, m_102) 변환. conversation ID는 LangGraph thread_id로도 쓴다."""

import re

# PostgreSQL BIGINT의 최댓값. 넘는 값은 조회 자체가 실패하므로 없는 ID로 본다.
MAX_ID = 2**63 - 1
_NUMBER = re.compile(r"[1-9][0-9]*")


def format_conversation_id(conversation_id: int) -> str:
    return f"c_{conversation_id}"


def format_message_id(message_id: int) -> str:
    return f"m_{message_id}"


def parse_conversation_id(value: str) -> int | None:
    """형식이 틀리면 None."""
    return _parse(value, "c_")


def parse_message_id(value: str) -> int | None:
    """형식이 틀리면 None."""
    return _parse(value, "m_")


def _parse(value: str, prefix: str) -> int | None:
    if not value.startswith(prefix) or _NUMBER.fullmatch(value, len(prefix)) is None:
        return None
    number = int(value[len(prefix) :])
    return number if number <= MAX_ID else None
