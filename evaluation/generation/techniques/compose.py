"""켠 기법에 맞춰 LLM에 보낼 글을 조립한다. 기법을 모두 끄면 기법이 생기기 전의 베이스라인과 똑같은 글이 된다.

기법 파일은 서로를 모르고, 어떤 순서로 붙일지는 여기서만 정한다.
"""

from evaluation.generation.techniques.history import history_messages
from src.config import GenerationConfig


def build_system_prompt(base: str, options: GenerationConfig) -> str:
    """베이스라인의 시스템 프롬프트에 켠 기법의 지시문을 더한다.

    history는 지시문을 더하지 않는다. 더하면 앞 대화가 없는 문항의 요청까지 달라진다.
    """
    return base


def build_messages(
    system_prompt: str,
    question: str,
    contexts: list[dict],
    history: list[dict],
    options: GenerationConfig,
) -> list[tuple[str, str]]:
    """답변 생성에 보낼 메시지. 앞 대화는 시스템 프롬프트와 이번 질문 사이에 넣는다."""
    context_text = "\n\n".join(context["text"] for context in contexts)
    return [
        ("system", system_prompt),
        *history_messages(history),
        ("human", f"참고 문서:\n{context_text}\n\n질문:\n{question}"),
    ]
