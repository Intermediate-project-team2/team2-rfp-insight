"""conversation 하나에서 에이전트가 밟은 흐름을 보여 준다. DB를 읽기만 하고, LLM을 부르지 않으므로 비용이 없다.

LangGraph는 node를 하나 실행할 때마다 state를 checkpoints 테이블에 저장한다(thread_id가 conversation ID).
이 기록에서 node 순서, 고른 도구와 인자, 도구 결과, token 수, 걸린 시간을 읽는다.

실행: 서버를 Docker로 실행한 상태에서 (스크립트는 image에 없으므로 표준 입력으로 넘긴다)
    docker compose exec -T api python - < scripts/trace_conversation.py                # 최근 conversation 목록
    docker compose exec -T api python - c_7 < scripts/trace_conversation.py            # c_7의 흐름
    docker compose exec -T api python - c_7 --full < scripts/trace_conversation.py     # 도구 결과와 답변을 줄이지 않음
"""

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 파일로 실행할 때(python scripts/trace_conversation.py)만 저장소 폴더를 import 경로에 넣는다.
if "__file__" in globals():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402
from langgraph.checkpoint.base import CheckpointTuple  # noqa: E402
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # noqa: E402

from src.agents.nodes import ANSWER_TOOL  # noqa: E402
from src.config import load_settings  # noqa: E402
from src.db.database import create_checkpointer_pool  # noqa: E402
from src.utils.ids import format_conversation_id  # noqa: E402

KST = timezone(timedelta(hours=9))
SHORT_LENGTH = 200
# 다음에 실행할 node는 checkpoint에 "branch:to:<node>" channel로 남는다.
NEXT_NODE_PREFIX = "branch:to:"
# node가 exception으로 끝나면 그 직전 checkpoint에 이 channel로 repr(exception)이 남는다. 재시도가 성공해도 지워지지 않는다.
ERROR_CHANNEL = "__error__"

RECENT_CONVERSATIONS = """
SELECT c.id,
       c.created_at,
       (SELECT count(*) FROM messages m WHERE m.conversation_id = c.id AND m.role = 'user') AS question_count,
       (SELECT m.content FROM messages m
         WHERE m.conversation_id = c.id AND m.role = 'user' ORDER BY m.id LIMIT 1) AS first_question
  FROM conversations c
 ORDER BY c.id DESC
 LIMIT 20
"""


def one_line(value: object, full: bool) -> str:
    text = " ".join(str(value).split())
    return text if full or len(text) <= SHORT_LENGTH else text[:SHORT_LENGTH] + "…"


def message_text(message: AIMessage) -> str:
    """Responses API는 content를 block 목록으로 준다. text block만 모은다."""
    if isinstance(message.content, str):
        return message.content
    return "".join(block.get("text", "") for block in message.content if isinstance(block, dict))


def checkpoint_time(item: CheckpointTuple) -> datetime:
    return datetime.fromisoformat(item.checkpoint["ts"]).astimezone(KST)


def next_nodes(item: CheckpointTuple) -> list[str]:
    values = item.checkpoint["channel_values"]
    return [key.removeprefix(NEXT_NODE_PREFIX) for key in values if key.startswith(NEXT_NODE_PREFIX)]


def failed_error_types(item: CheckpointTuple) -> list[str]:
    """이 checkpoint 다음 node가 실패했으면 오류 종류. 오류 문구에는 API key 일부가 들어 있을 수 있어 종류만 꺼낸다.

    AnswerFormatError의 문구는 우리 코드가 만들고 틀린 출처가 들어 있으므로 그대로 보여 준다.
    """
    types = []
    for _task_id, channel, value in item.pending_writes or []:
        if channel == ERROR_CHANNEL:
            matched = re.match(r"[A-Za-z_][A-Za-z0-9_.]*", str(value))
            error_type = matched.group() if matched else "알 수 없는 오류"
            types.append(str(value) if error_type == "AnswerFormatError" else error_type)
    return types


def split_runs(items: list[CheckpointTuple]) -> list[list[CheckpointTuple]]:
    """질문(또는 재시도) 하나가 run 하나다. 그래프에 입력이 들어올 때마다 source가 input인 checkpoint가 생긴다."""
    runs: list[list[CheckpointTuple]] = []
    for item in items:
        if item.metadata.get("source") == "input" or not runs:
            runs.append([])
        runs[-1].append(item)
    return runs


def print_run(number: int, run: list[CheckpointTuple], seen: set[str], source_count: int, full: bool) -> int:
    """run 하나를 출력하고, 끝났을 때 쌓인 출처 수를 돌려준다."""
    print(f"\n질문 {number}  ({checkpoint_time(run[0]):%Y-%m-%d %H:%M:%S} KST)")
    llm_calls = tool_calls = input_tokens = output_tokens = 0
    previous = run[0]
    for item in run[1:]:
        values = item.checkpoint["channel_values"]
        nodes = next_nodes(previous)
        node = ", ".join(nodes) if nodes else "start"
        seconds = (checkpoint_time(item) - checkpoint_time(previous)).total_seconds()
        head = f"  {checkpoint_time(item):%H:%M:%S}  {node:<6} {seconds:6.2f}초  "
        pad = " " * len(head)
        lines: list[str] = []
        if failed_error_types(previous):
            # 재시도를 시작한 시각은 기록에 없어서, 실패한 뒤 다시 보낼 때까지 기다린 시간을 뺄 수 없다.
            lines.append("재시도로 성공 (걸린 시간에 재시도까지 기다린 시간이 들어 있음)")

        new_messages = [message for message in values.get("messages", []) if message.id not in seen]
        if node == "start":
            # 재시도한 질문은 같은 id로 다시 들어오므로 새 message가 아니어도 마지막 질문을 보여 준다.
            questions = [message for message in values.get("messages", []) if isinstance(message, HumanMessage)]
            if questions:
                lines.append(f"질문: {one_line(questions[-1].content, full)}")
        for message in new_messages:
            seen.add(message.id)
            if isinstance(message, ToolMessage):
                # 다른 도구와 함께 내서 받지 않은 답변에 돌려준 오류는 도구 실행이 아니다.
                tool_calls += message.name != ANSWER_TOOL
                status = "" if message.status == "success" else f" [{message.status}]"
                lines.append(f"← {message.name}{status}: {one_line(message.content, full)}")
            elif isinstance(message, AIMessage) and node != "answer":
                llm_calls += 1
                usage = message.usage_metadata or {}
                input_tokens += usage.get("input_tokens", 0)
                output_tokens += usage.get("output_tokens", 0)
                cached = usage.get("input_token_details", {}).get("cache_read", 0)
                tokens = f"(입력 {usage.get('input_tokens', '?')} token 중 cache {cached}, 출력 {usage.get('output_tokens', '?')})"
                if message.tool_calls:
                    for call in message.tool_calls:
                        if call["name"] == ANSWER_TOOL:
                            # 답변 본문은 answer가 검사한 뒤의 결과(아래 result)로 보여 준다.
                            lines.append("→ 답변을 냄")
                        else:
                            lines.append(f"→ {call['name']}({json.dumps(call['args'], ensure_ascii=False)})")
                    lines.append(tokens)
                else:
                    lines.append(f"도구 없이 끝냄: {one_line(message_text(message), full)} {tokens}")

        new_source_count = len(values.get("sources") or {})
        if new_source_count != source_count:
            lines.append(f"출처 {new_source_count}개 (+{new_source_count - source_count})")
            source_count = new_source_count

        result = values.get("result")
        if node == "answer" and result:
            # 답변은 agent가 낸다. answer는 출처가 틀린 답변을 다시 쓰게 할 때만 LLM을 부르고,
            # 그 호출은 message로 남지 않아 token 수를 알 수 없다.
            for draft in values.get("rejected_drafts") or []:
                llm_calls += 1
                lines.append(f"출처가 틀려 다시 씀: {draft['reason']}")
                lines.append(f"  버린 답변: {one_line(draft['content'], full)}")
            lines.append(f"{result['type']}: {one_line(result['content'], full)}")
            for citation in result["citations"]:
                quote = "" if citation["quote"] is None else f" “{one_line(citation['quote'], full)}”"
                if citation.get("client_id") is not None:
                    # 고객사 프로필의 출처는 공고 문서가 아니라서 doc_id와 page가 없다.
                    where = f"{citation['client_id']} {citation['field']}"
                else:
                    page = "위치 없음" if citation["page"] is None else f"{citation['page']}쪽"
                    where = f"{citation['doc_id']} {page}"
                lines.append(f"  [{citation['number']}] {where}{quote}")

        print(head + (lines[0] if lines else ""))
        for line in lines[1:]:
            print(pad + line)
        for error_type in failed_error_types(item):
            print(f"  {'':8}  {', '.join(next_nodes(item)):<6} {'':8}  실패: {one_line(error_type, full)}")
        previous = item

    total = (checkpoint_time(run[-1]) - checkpoint_time(run[0])).total_seconds()
    print(
        f"  합계: {total:.1f}초, LLM 호출 {llm_calls}번, 도구 실행 {tool_calls}번, "
        f"agent의 token 입력 {input_tokens} / 출력 {output_tokens}"
    )
    unfinished = next_nodes(run[-1])
    if unfinished:
        reason = "실패한 뒤 재시도하지 않았습니다" if failed_error_types(run[-1]) else "지금 실행 중이거나 서버가 도중에 꺼졌습니다"
        print(f"  끝나지 않음: {', '.join(unfinished)} node가 끝난 기록이 없습니다. {reason}.")
    return source_count


async def main() -> int:
    parser = argparse.ArgumentParser(description="conversation에서 에이전트가 밟은 흐름을 보여 준다.")
    parser.add_argument("conversation_id", nargs="?", help="예: c_7. 생략하면 최근 conversation 목록을 보여 준다.")
    parser.add_argument("--full", action="store_true", help="도구 결과와 답변을 줄이지 않고 모두 보여 준다.")
    args = parser.parse_args()

    settings = load_settings()
    if settings.database_url is None:
        print("FAIL: RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.", file=sys.stderr)
        return 1

    async with create_checkpointer_pool(settings.database_url) as pool:
        if args.conversation_id is None:
            async with pool.connection() as connection:
                rows = await (await connection.execute(RECENT_CONVERSATIONS)).fetchall()
            print("최근 conversation (conversation ID, 만든 시각, 질문 수, 첫 질문)")
            for row in rows:
                print(
                    f"  {format_conversation_id(row['id']):<6} {row['created_at'].astimezone(KST):%Y-%m-%d %H:%M}  "
                    f"{row['question_count']}개  {one_line(row['first_question'] or '(질문 없음)', False)}"
                )
            return 0

        config = {"configurable": {"thread_id": args.conversation_id}}
        items = [item async for item in AsyncPostgresSaver(pool).alist(config)]

    if not items:
        print(f"FAIL: {args.conversation_id}의 기록이 없습니다. conversation ID를 확인하세요.", file=sys.stderr)
        return 1
    # alist는 최신 순으로 준다.
    items.reverse()
    seen: set[str] = set()
    source_count = 0
    for number, run in enumerate(split_runs(items), start=1):
        source_count = print_run(number, run, seen, source_count, args.full)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
