"""DB의 정수 ID와 API의 문자열 ID(c_7) 변환. conversation ID는 LangGraph thread_id로도 쓴다."""


def format_conversation_id(conversation_id: int) -> str:
    return f"c_{conversation_id}"
