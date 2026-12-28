"""앞 대화 반영(history). 다시 쓴 질문은 검색에, 앞 대화는 답변 생성에 쓴다.

"그럼 기간은?" 같은 후속 질문은 그 글만으로는 어느 사업인지 알 수 없어 검색이 엇나간다. 그래서 검색용 질문을 따로 만든다.
답변 생성에는 원래 질문과 앞 대화를 준다. 다시 쓴 질문만 주면 "그 초안을 고쳐 달라" 같은 질문에서 모델이 초안을 볼 수 없다.
"""

REWRITE_PROMPT = """앞 대화와 후속 질문을 보고, 후속 질문을 앞 대화 없이도 뜻이 통하는 검색용 질문 하나로 다시 쓰세요.

1. "그 사업", "거기", "둘 다"처럼 가리키는 말은 앞 대화에 나온 기관명과 사업명으로 바꾸세요.
2. 앞 대화에서 정한 조건(기간, 금액, 대상)이 후속 질문에도 이어지면 함께 적으세요.
3. 앞 대화에도 후속 질문에도 없는 내용은 넣지 마세요.
4. 질문에 답하지 말고, 다시 쓴 질문만 한 줄로 쓰세요.
"""

# 질문셋의 role(user, assistant)을 지시문에 쓰는 말과 LangChain의 메시지 종류로 바꾼다
SPEAKERS = {"user": "사용자", "assistant": "답변"}
MESSAGE_TYPES = {"user": "human", "assistant": "ai"}


def rewrite_question(llm, question: str, history: list[dict]) -> str | None:
    """앞 대화가 없어도 뜻이 통하는 검색용 질문을 만든다. LLM을 한 번 부른다. 모델이 빈 글을 주면 None."""
    conversation = "\n".join(f"{SPEAKERS[turn['role']]}: {turn['content']}" for turn in history)
    response = llm.invoke([
        ("system", REWRITE_PROMPT),
        ("human", f"앞 대화:\n{conversation}\n\n후속 질문:\n{question}"),
    ])
    # 여러 줄로 답해도 검색어 한 줄로 만든다
    return " ".join(response.text.split()) or None


def history_messages(history: list[dict]) -> list[tuple[str, str]]:
    """앞 대화를 답변 생성에 넣을 메시지로 바꾼다. 실제 대화처럼 사용자와 답변이 번갈아 나온다."""
    return [(MESSAGE_TYPES[turn["role"]], turn["content"]) for turn in history]
