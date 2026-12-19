from dotenv import load_dotenv
from langchain_openai import ChatOpenAI


def create_llm(
    model: str,
    **kwargs,
) -> ChatOpenAI:
    """모델명과 생성 설정을 받아 LLM 객체를 생성한다."""

    load_dotenv()

    return ChatOpenAI(
        model=model,
        **kwargs,
    )
