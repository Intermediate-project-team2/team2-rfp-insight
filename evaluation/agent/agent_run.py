"""질문셋 파일을 서버와 같은 에이전트 그래프로 풀고, 생성 평가(evaluation.generation)가 채점할 파일을 만든다.

실제 LLM과 실제 임베딩을 부르므로 비용이 든다. 저장소 루트에서 실행한다.

    python -m evaluation.agent.agent_run --questions data/evaluation/v0/v0_questions_50.json --limit 5
    python -m evaluation.generation score --run 01-baseline --target agent

서버 API를 거치지 않고 그래프를 직접 부르는 이유는 API로는 알 수 없는 값을 남기기 위해서다.
- answer node가 답변을 다시 쓰게 한 LLM 호출의 토큰(그 응답은 message로 남지 않는다)
- 모델에게 준 자료 전부(contexts). API는 출처만 돌려준다
- 맥락 유지 문항의 이전 assistant 답. API로는 질문만 넣을 수 있다
- 반복 한도. 서버에는 한도가 없다(langgraph 기본값 10007)
그래프와 도구는 src/main.py의 build_agent_graph를 그대로 쓰고, 에이전트 코드는 고치지 않는다.
V0(문항의 version이 V0)는 본문 검색과 metadata 조회 모두 V0 문서 10건 안에서만, 에이전트 질문셋 AG-V0는 공고 8건 안에서만 한다
(evaluation/corpus.py). 그 밖의 질문셋은 서버처럼 전체 문서를 쓴다.
문항에 as_of_date(질문한 날)가 있으면 지시문의 오늘 날짜와 고객사 도구의 기준일에 그 날짜를 넣는다. 없으면 실제 오늘이다.

실험 이름은 실험설정 파일 이름이다(docs/experiment-naming.md). {RFP_DATA_DIR}/runs/{실험 이름}/agent/에 쓰는 파일
- answers.jsonl, run_info.json: evaluation/generation/README.md의 형식. 채점기가 읽는다.
  run_info.json의 agent.llm_inputs에는 node마다 LLM이 받은 지시문, 도구 설명, 답변 형식을 적는다
- agent_records.jsonl: 문항마다 LLM 호출, 도구 호출, 검색 결과(점수 포함, CE 검색기면 CE가 점수를 매긴 parent 전체), metadata로 받은 예산·기간, 받은 고객사 프로필의 종류, 출처, 출처가 틀려 버린 답변. RFP 내용이 있으므로 공유하지 않는다
- agent_summary.json: 숫자만 든 요약(evaluation/agent/agent_metrics.py). 공유할 수 있다
"""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from dotenv import dotenv_values
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel

from evaluation import runs
from evaluation.corpus import ScopedRetriever, scoped_session_factory, search_doc_ids
from src.agents.nodes import ANSWER_TOOL, AnswerFormatError, kst_today
from src.config import PROJECT_ROOT, ConfigurationError, Settings, load_settings, require_parent_chunk_file
from src.retrieval.contract import Retriever, RetrievedChunk
from src.retrieval.parent_reranker import RetrievalTrace
from src.vectorstore.chroma import IndexUnavailable

from ..generation.files import (
    RunPaths,
    append_jsonl,
    load_questions,
    load_run_info,
    question_set_version,
    recorded_question_path,
    run_paths,
    run_question_path,
)
from ..generation.judge import TRACING_VARIABLES, TRUE_WORDS
from ..generation.runner import select_qids
from ..generation.schema import EvalInputError, Question
from .agent_metrics import RECORDS_FILE, format_summary, load_records, write_summary

# 그래프 step 수. agent와 tools를 한 번 오가면 2 step이므로 도구 호출로는 약 12번이다.
DEFAULT_RECURSION_LIMIT = 25
RETRIEVE_TOOL = "retrieve_with_query_and_doc_ids"
METADATA_TOOLS = ("select_rfp_with_metadata", "select_metadata_with_doc_ids")
CLIENT_TOOLS = ("select_clients_with_profile", "select_profile_with_client_ids")
# 도구 이름 → 종류(src/agents/tools의 파일 이름). 질문셋의 expected_tools는 이 종류로 적는다(data/evaluation/agent/README.md).
TOOL_KINDS = {
    **{name: "notices" for name in METADATA_TOOLS},
    RETRIEVE_TOOL: "retrieve",
    **{name: "clients" for name in CLIENT_TOOLS},
    "calculate": "calculate",
    "days_between": "calculate",
}
# 계산 도구 결과는 문서가 아니지만 모델이 본 자료이므로 contexts에 이 이름으로 넣는다.
CALCULATION_DOC_ID = "계산"
# 고객사 도구 결과도 같다. 찾은 조건(인자)에 따라 보여 주는 행이 달라지므로 호출마다 인자와 함께 넣는다.
CLIENT_DOC_ID = "고객사"
# answer가 답변을 버린 이유(src/agents/nodes.py의 build_citations가 내는 문구)의 앞부분과 그 종류
REJECTION_KINDS = (
    ("답변 본문의 번호와 출처 목록이 맞지 않습니다", "marker_mismatch"),
    ("도구 결과에 없는 출처를 인용했습니다", "unknown_source"),
)


class RunStopped(RuntimeError):
    """다음 문항도 같은 이유로 실패할 오류(인증 실패, 사용 한도 초과). 실행 전체를 멈추고, 그 문항은 기록하지 않는다."""


def rerank_record(trace: RetrievalTrace) -> dict:
    """CE가 점수를 매긴 parent 전체를 CE 순위 순서로 적는다. 본문은 넣지 않는다.

    hits는 이 중 앞의 top_k개다. rank_before와 score_before는 CE에 넘기기 전의 순위와 점수로, [hybrid]가 없으면
    벡터 검색의 parent 순위와 점수이고 있으면 HybridRetriever가 돌려준 순위와 점수다.
    child_count는 벡터 검색이 찾은 child 수이고, [hybrid]가 있으면 알 수 없어 None이다.
    truncated는 본문이 길어 CE가 앞부분만 읽은 parent다.
    """
    return {
        "child_count": trace.child_count,
        "candidates": [
            {"chunk_id": parent.candidate.chunk.chunk_id, "doc_id": parent.candidate.chunk.doc_id,
             "rank_before": parent.candidate.dense_rank, "score_before": parent.candidate.dense_score,
             "ce_rank": parent.rank, "ce_score": parent.ce.score, "truncated": parent.ce.truncated}
            for parent in trace.parents
        ],
    }


class RecordingRetriever:
    """검색기를 감싸 호출마다 질의, 범위, 결과(점수와 순위 포함)를 남긴다.

    LLM에게 가는 도구 결과에는 점수가 없으므로, 점수를 보려면 검색기 단계에서 기록해야 한다.
    CE 검색기([reranking])면 LLM이 받지 못한 parent까지 CE가 점수를 매긴 전부를 rerank에 남긴다(rerank_record).
    """

    def __init__(self, inner: ScopedRetriever):
        self._inner = inner
        self._calls: list[dict] = []
        self._turn: Callable[[], int] = lambda: 0

    async def retrieve(self, query: str, doc_ids: list[str] | None = None, top_k: int = 4) -> list[RetrievedChunk]:
        turn = self._turn()
        started = perf_counter()
        hits, trace = await self._inner.retrieve_with_trace(query, doc_ids, top_k)
        call = {
            "turn": turn,
            "query": query,
            "doc_ids": doc_ids,
            "top_k": top_k,
            "latency_sec": round(perf_counter() - started, 3),
            "hits": [hit.model_dump(exclude={"text"}) for hit in hits],
        }
        if trace is not None:
            call["rerank"] = rerank_record(trace)
        self._calls.append(call)
        return hits

    def start(self, turn: Callable[[], int]) -> None:
        """문항을 시작할 때 부른다. turn은 그때까지 끝난 LLM 호출 수로, LLM이 한 번에 함께 부른 검색은 값이 같다."""
        self._calls, self._turn = [], turn

    def take(self) -> list[dict]:
        """지금까지의 기록을 돌려주고 비운다. 문항마다 한 번 부른다."""
        calls, self._calls = self._calls, []
        return calls


class QuestionDate:
    """그래프와 고객사 도구에 줄 오늘 날짜. 문항에 as_of_date가 있으면 그 날짜, 없으면 실제 오늘(KST)이다.

    공고의 마감이 2024~2025년이라 실제 오늘을 주면 모든 공고가 마감된 것으로 보인다. 그래프는 한 번만 만들므로
    build_agent_graph에는 이 객체를 today로 넘기고, 문항을 시작할 때마다 start로 날짜를 바꾼다.
    """

    def __init__(self):
        self._date: date | None = None

    def start(self, question: Question) -> None:
        self._date = date.fromisoformat(question.as_of_date) if question.as_of_date else None

    def __call__(self) -> date:
        return self._date or kst_today()


class UsageRecorder(BaseCallbackHandler):
    """LLM 호출마다 어느 node에서 불렀는지와 토큰 수를 남긴다. 제공자가 토큰 수를 주지 않으면 None이다."""

    # 이벤트 루프 안에서 차례로 부르게 한다. 다른 thread에서 부르면 시작과 끝의 순서가 섞일 수 있다.
    run_inline = True

    def __init__(self):
        self._nodes: dict[Any, str | None] = {}
        self.calls: list[dict] = []

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs) -> None:
        self._nodes[run_id] = (metadata or {}).get("langgraph_node")

    def on_llm_end(self, response, *, run_id, **kwargs) -> None:
        usage = None
        try:
            message = response.generations[0][0].message
            usage = message.usage_metadata
        except (AttributeError, IndexError):
            pass
        usage = usage or {}
        self.calls.append({
            "node": self._nodes.pop(run_id, None),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cached_input_tokens": (usage.get("input_token_details") or {}).get("cache_read"),
            "reasoning_tokens": (usage.get("output_token_details") or {}).get("reasoning"),
        })

    def on_llm_error(self, error, *, run_id, **kwargs) -> None:
        self.calls.append({"node": self._nodes.pop(run_id, None), "input_tokens": None, "output_tokens": None,
                           "cached_input_tokens": None, "reasoning_tokens": None, "failed": True})


def _jsonable(value: Any) -> Any:
    """JSON 파일에 쓸 수 있는 값으로 바꾼다. 답변 형식으로 넘긴 pydantic class는 JSON schema로 적는다."""
    def default(item: Any) -> Any:
        if isinstance(item, type) and issubclass(item, BaseModel):
            return item.model_json_schema()
        return str(item)

    return json.loads(json.dumps(value, ensure_ascii=False, default=default))


class NodeInputRecorder(BaseCallbackHandler):
    """node마다 LLM에 처음 넘긴 지시문(system message), 도구 설명(tools), 답변 형식(response_format)을 남긴다.

    코드의 상수를 읽지 않고 모델 client로 넘어가는 값을 받아 적으므로, 모델이 실제로 받는 내용이다.
    실행 한 번에 하나만 만들어 모든 문항이 함께 쓴다. 지시문의 오늘 날짜는 그 node를 처음 부른 문항의 날짜이고,
    문항마다의 날짜는 agent_records.jsonl의 today에 있다.
    answer는 출처가 틀린 답변을 다시 쓰게 할 때만 LLM을 부르므로, 그런 문항이 없으면 answer는 남지 않는다.
    다시 쓰게 할 때 덧붙이는 message(버린 답변과 틀린 이유)는 적지 않는다.
    """

    run_inline = True

    def __init__(self):
        self.nodes: dict[str, dict] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, invocation_params=None,
                            **kwargs) -> None:
        node = (metadata or {}).get("langgraph_node")
        if node is None or node in self.nodes:
            return
        params = invocation_params or {}
        first = messages[0][0] if messages and messages[0] else None
        self.nodes[node] = {
            "system_prompt": first.content if first is not None and first.type == "system" else None,
            "tools": _jsonable(params.get("tools")),
            "response_format": _jsonable(params.get("response_format")),
        }


def to_messages(question: Question) -> list[AnyMessage]:
    """앞 대화(history)를 먼저 넣고 질문을 넣는다. 서버의 같은 conversation에서 이어 묻는 것과 같은 입력이다."""
    messages: list[AnyMessage] = []
    for turn in question.history:
        if turn["role"] == "user":
            messages.append(HumanMessage(turn["content"]))
        elif turn["role"] == "assistant":
            messages.append(AIMessage(turn["content"]))
        else:
            raise EvalInputError(f"질문셋의 {question.qid}: history의 role은 user 또는 assistant여야 합니다")
    messages.append(HumanMessage(question.question))
    return messages


def _sum(values: list[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def collect_tool_results(messages: list[AnyMessage]) -> tuple[list[dict], list[dict]]:
    """이번 실행의 도구 호출 목록과, 모델에게 준 자료(contexts)를 만든다.

    contexts의 형식은 evaluation/generation/README.md를 따른다. 검색 결과는 chunk마다, metadata 결과는 공고마다,
    고객사 도구와 계산 도구의 결과는 호출마다 하나다. 같은 자료를 여러 번 받았으면 한 번만 넣는다.
    도구 호출에는 종류(kind, TOOL_KINDS)를 함께 적는다. 없는 도구를 불렀으면 None이다.
    agent가 답변을 낼 때 부르는 AnswerDraft는 정보를 찾는 도구가 아니므로 세지 않는다. 그대로 세면 도구 없이 답해야 하는
    문항도 도구를 쓴 것으로 나온다. 통과한 답변은 answer node가 지우지만, 다른 도구와 함께 불러 받지 않은 답변과
    두 번 다 틀려 저장하지 못한 답변은 messages에 남아 있다.
    """
    calls_by_id: dict[str, dict] = {}
    tool_calls: list[dict] = []
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["name"] == ANSWER_TOOL:
                    continue
                record = {"name": call["name"], "kind": TOOL_KINDS.get(call["name"]), "args": call["args"],
                          "status": None}
                calls_by_id[call["id"]] = record
                tool_calls.append(record)

    contexts: list[dict] = []
    seen: set[tuple] = set()

    def add(chunk_id: str | None, doc_id: str, text: str) -> None:
        key = (chunk_id, doc_id, text)
        if key not in seen:
            seen.add(key)
            contexts.append({"chunk_id": chunk_id, "doc_id": doc_id, "text": text})

    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        call = calls_by_id.get(message.tool_call_id)
        failed = message.status == "error"
        if call is not None:
            call["status"] = "error" if failed else "ok"
        if failed:
            continue
        if message.name == RETRIEVE_TOOL:
            for chunk in json.loads(message.content)["chunks"]:
                add(chunk["source_id"], chunk["doc_id"], chunk["text"])
        elif message.name in METADATA_TOOLS:
            for document in json.loads(message.content)["documents"]:
                add(None, document["doc_id"], json.dumps(document, ensure_ascii=False))
        else:
            args = json.dumps(call["args"], ensure_ascii=False) if call else ""
            doc_id = CLIENT_DOC_ID if message.name in CLIENT_TOOLS else CALCULATION_DOC_ID
            add(None, doc_id, f"{message.name}({args}) = {message.content}")
    return tool_calls, contexts


def metadata_values(contexts: list[dict]) -> list[dict]:
    """LLM이 metadata 도구에서 받은 예산과 사업기간. 본문을 검색하지 않고도 정답 근거를 찾았는지 볼 때 쓴다."""
    values = []
    for context in contexts:
        if context["chunk_id"] is not None or context["doc_id"] in (CALCULATION_DOC_ID, CLIENT_DOC_ID):
            continue
        document = json.loads(context["text"])
        value = {
            "doc_id": document["doc_id"],
            "budget_krw": (document["budget"] or {}).get("value_krw"),
            "duration_text": (document["duration"] or {}).get("text"),
        }
        # 같은 공고를 두 도구로 받으면 contexts에는 유사도 점수만 다른 두 줄이 있다.
        if value not in values:
            values.append(value)
    return values


def client_fields(sources: dict) -> list[dict]:
    """LLM이 고객사 도구에서 받은 프로필의 종류. 고객사마다 받은 field(clients, qualifications, projects, staff)를 적는다.

    sources는 그래프 state의 sources(도구가 찾은 근거)다. 정답 근거의 고객사 프로필을 받았는지 볼 때 쓴다.
    """
    fields: dict[str, set[str]] = {}
    for source in sources.values():
        if source.get("client_id") is not None:
            fields.setdefault(source["client_id"], set()).add(source["field"])
    return [{"client_id": client_id, "fields": sorted(fields[client_id])} for client_id in sorted(fields)]


def _is_fatal(error: BaseException) -> bool:
    """에이전트의 실패가 아니라 API 쪽 문제면 그 문항을 기록하지 않고 실행을 멈춘다. --resume으로 그 문항부터 다시 푼다.

    - 인증 실패, 권한 없음, 사용 한도 초과(RateLimitError의 insufficient_quota): 다음 문항도 실패한다.
    - 분당 한도(RateLimitError), 타임아웃과 연결 오류(APIConnectionError), 서버 오류(InternalServerError):
      다시 하면 되는 실패다. 문항의 결과로 기록하면 --resume이 건너뛰어 되돌릴 수 없다.
    SDK가 설정의 max_retries만큼 다시 시도한 뒤에도 실패했을 때만 여기로 온다.
    """
    import openai

    # APITimeoutError는 APIConnectionError의 한 종류다.
    return isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError, openai.RateLimitError,
                              openai.APIConnectionError, openai.InternalServerError))


def rejection_kind(reason: str) -> str:
    """버린 답변이 왜 틀렸는지. reason은 src/agents/nodes.py의 build_citations가 낸 문구다."""
    for prefix, kind in REJECTION_KINDS:
        if reason.startswith(prefix):
            return kind
    return "other"


def rejected_drafts(values: dict, error: BaseException | None) -> list[dict]:
    """answer가 출처가 틀려 버린 답변(reason, content, source_ids)에 틀린 종류(kind)를 붙인다.

    다시 써서 성공하면 state의 rejected_drafts에 있다. 두 번 다 틀려 실패하면 state가 저장되지 않으므로,
    answer가 버린 답변 전부를 JSON으로 담아 낸 AnswerFormatError의 문구에서 읽는다.
    """
    if isinstance(error, AnswerFormatError):
        try:
            drafts = json.loads(str(error))
        except json.JSONDecodeError:
            drafts = []
    elif error is None:
        drafts = values.get("rejected_drafts") or []
    else:
        # 다시 쓰는 도중 LLM 호출이 실패하는 등 다른 오류로 끝나면 버린 답변은 남지 않는다.
        drafts = []
    if not isinstance(drafts, list):
        drafts = []
    return [{**draft, "kind": rejection_kind(draft.get("reason", ""))} for draft in drafts if isinstance(draft, dict)]


def describe_error(error: BaseException, recursion_limit: int, drafts: list[dict]) -> tuple[str, str]:
    """(종류, 기록할 문구). OpenAI 오류 문구에는 key 일부가 들어 있을 수 있으므로 문구 대신 오류 종류만 남긴다."""
    if isinstance(error, GraphRecursionError):
        return "recursion_limit", f"반복 한도({recursion_limit} step)를 넘었습니다."
    if isinstance(error, AnswerFormatError):
        # 오류 문구는 버린 답변 전체(JSON)다. 답변 본문은 agent_records.jsonl의 rejected_drafts에 따로 남기고,
        # 여기에는 횟수와 마지막 이유(코드가 정한 문장)만 쓴다.
        if drafts:
            return "answer_format", (f"AnswerFormatError: 출처가 틀린 답변 {len(drafts)}번. "
                                     f"마지막 이유: {drafts[-1].get('reason')}")
        return "answer_format", f"AnswerFormatError: {error}"
    return "other", type(error).__name__


async def answer_question(
    graph: CompiledStateGraph,
    retriever: RecordingRetriever,
    question: Question,
    *,
    model: str,
    recursion_limit: int,
    today: QuestionDate | None = None,
    node_inputs: NodeInputRecorder | None = None,
) -> tuple[dict, dict]:
    """문항 하나를 새 thread에서 풀고 (answers.jsonl의 한 줄, agent_records.jsonl의 한 줄)을 돌려준다.

    today는 그래프를 만들 때 넘긴 것과 같은 객체여야 한다. 주면 이 문항의 as_of_date가 지시문의 오늘 날짜가 된다.
    node_inputs를 주면 node마다 LLM이 받은 지시문과 도구 설명을 거기에 남긴다.
    """
    if today is not None:
        today.start(question)
    usage = UsageRecorder()
    config = {
        "configurable": {"thread_id": f"eval-{question.qid}-{uuid.uuid4().hex}"},
        "recursion_limit": recursion_limit,
        "callbacks": [usage, *([node_inputs] if node_inputs is not None else [])],
    }
    retriever.start(lambda: len(usage.calls))
    failure: Exception | None = None
    error_kind = error_text = None
    started = perf_counter()
    try:
        await graph.ainvoke({"messages": to_messages(question), "result": None}, config)
    except Exception as error:  # noqa: BLE001 - 문항 하나의 실패는 기록하고 다음 문항으로 간다
        if _is_fatal(error):
            raise RunStopped(f"{type(error).__name__}: API 오류(인증, 사용 한도, 연결)로 실행을 멈춥니다. {question.qid}은(는) "
                             "기록하지 않았습니다. 원인을 해결한 뒤 --resume으로 이어서 실행하세요.") from None
        failure = error
    latency = round(perf_counter() - started, 3)

    # 실패해도 그때까지의 message(도구 결과)는 checkpoint에 남아 있다.
    state = await graph.aget_state(config)
    drafts = rejected_drafts(state.values, failure)
    if failure is not None:
        error_kind, error_text = describe_error(failure, recursion_limit, drafts)
    messages = state.values.get("messages", [])[len(question.history):]
    result = state.values.get("result") if error_kind is None else None
    tool_calls, contexts = collect_tool_results(messages)
    llm_calls = usage.calls
    answer_row = {
        "qid": question.qid,
        "answer": result["content"] if result else None,
        "contexts": contexts,
        "model": model,
        "latency_sec": latency,
        "input_tokens": _sum([call["input_tokens"] for call in llm_calls]),
        "output_tokens": _sum([call["output_tokens"] for call in llm_calls]),
        "error": error_text,
    }
    record = {
        "qid": question.qid,
        "category": question.category,
        "expected_behavior": question.expected_behavior,
        # 지시문에 넣은 오늘 날짜. 문항의 as_of_date가 없으면 실제 오늘이다
        "today": today().isoformat() if today is not None else None,
        "result_type": result["type"] if result else None,
        "error_kind": error_kind,
        "error": error_text,
        "latency_sec": latency,
        "llm_calls": llm_calls,
        "tool_calls": tool_calls,
        "searches": retriever.take(),
        "metadata": metadata_values(contexts),
        "clients": client_fields(state.values.get("sources") or {}),
        "citations": result["citations"] if result else [],
        # 출처가 틀려 버린 답변. 한 번에 맞았으면 빈 리스트다.
        "rejected_drafts": drafts,
    }
    return answer_row, record


def answered_qids(records_path: Path) -> set[str]:
    """이어서 실행할 때 이미 끝낸 문항. 문항마다 답변을 먼저, 기록을 나중에 쓰므로 기록이 있는 문항이 끝난 문항이다."""
    if not records_path.is_file():
        return set()
    return {record["qid"] for record in load_records(records_path)}


def drop_unrecorded_answers(answers_path: Path, done: set[str]) -> int:
    """이어서 실행하기 전에 answers.jsonl에서 끝나지 않은 문항(done에 없음)의 줄을 지운다. 지운 줄 수를 돌려준다.

    답변을 쓰고 기록을 쓰기 전에 멈추면 답변만 남는다. 그 문항을 다시 풀면 같은 qid가 두 줄이 되어
    채점(load_answers)이 멈추므로, 다시 풀 문항의 옛 답변은 지우고 시작한다.
    """
    if not answers_path.is_file():
        return 0
    rows = load_records(answers_path)
    kept = [row for row in rows if row["qid"] in done]
    if len(kept) < len(rows):
        answers_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept),
                                encoding="utf-8", newline="\n")
    return len(rows) - len(kept)


async def run_questions(
    graph: CompiledStateGraph,
    retriever: RecordingRetriever,
    questions: list[Question],
    paths: RunPaths,
    *,
    model: str,
    recursion_limit: int,
    today: QuestionDate | None = None,
    node_inputs: NodeInputRecorder | None = None,
    progress: Callable[[str], None] = print,
) -> int:
    """문항을 하나씩 풀고 끝날 때마다 바로 저장한다. 중간에 멈춰도 끝낸 문항은 남는다. 저장한 문항 수를 돌려준다."""
    records_path = paths.dir / RECORDS_FILE
    for number, question in enumerate(questions, start=1):
        answer_row, record = await answer_question(
            graph, retriever, question, model=model, recursion_limit=recursion_limit, today=today,
            node_inputs=node_inputs,
        )
        # 답변을 먼저, 기록을 나중에 쓴다. 기록이 있어야 끝난 문항이다(answered_qids).
        append_jsonl(paths.answers, answer_row)
        append_jsonl(records_path, record)
        status = record["error_kind"] or "ok"
        rewrites = f" 출처가 틀려 다시 씀 {len(record['rejected_drafts'])}회" if record["rejected_drafts"] else ""
        progress(f"[{number}/{len(questions)}] {question.qid} {status} 도구 {len(record['tool_calls'])}회 "
                 f"LLM {len(record['llm_calls'])}회 {record['latency_sec']:.1f}초{rewrites}")
    return len(questions)


def check_tracing_off(environ, env_file_values) -> None:
    """LangSmith 기록이 켜져 있으면 질문과 RFP 원문이 외부로 나가므로 실행하지 않는다(채점기와 같은 규칙)."""
    for name in TRACING_VARIABLES:
        value = environ[name] if name in environ else env_file_values.get(name)
        if value is not None and value.strip().lower() in TRUE_WORDS:
            raise ConfigurationError(f"{name}이(가) 켜져 있습니다. RFP 내용이 외부로 기록되지 않도록 끄고 다시 실행하세요.")


def git_commit() -> str | None:
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip() or None


def build_run_info(run_id: str, changed: str, settings: Settings, *, question_set: str,
                   question_data: dict, index: dict | None, recursion_limit: int) -> dict:
    """run_info.json. 이름이 정해진 5개 필드 말고는 채점기가 summary.json에 그대로 옮긴다. RFP 내용은 넣지 않는다."""
    return {
        "run_id": run_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "question_set": question_set,
        # 채점기와 요약기가 이 위치(path)의 질문셋을 읽는다
        "question_data": question_data,
        # 검색과 metadata 조회의 문서 범위. null이면 전체 문서다
        "search_doc_ids": search_doc_ids(question_set),
        "context_mode": "retrieved",
        "changed": changed,
        "runner": "evaluation.agent.agent_run",
        "git_commit": git_commit(),
        "config_file": settings.config_file.name,
        "generation": {
            "provider": settings.llm.provider,
            "model": settings.llm.model,
            "timeout_seconds": settings.llm.timeout_seconds,
            "max_retries": settings.llm.max_retries,
        },
        "retrieval": {
            "top_k": settings.retrieval.top_k,
            "embedding_provider": settings.embedding.provider,
            "embedding_model": settings.embedding.model,
            "parent_child": runs.parent_child_record(settings),
            "reranking": runs.reranking_record(settings),
            "hybrid": runs.hybrid_record(settings),
            **(index or {}),
        },
        "agent": {"graph": "agent ⇄ tools → answer (답변은 agent가 쓰고 answer는 출처를 검사)",
                  "recursion_limit": recursion_limit},
    }


def add_llm_inputs(path: Path, nodes: dict[str, dict]) -> None:
    """run_info.json의 agent.llm_inputs에 node별 LLM 입력(NodeInputRecorder.nodes)을 적는다.

    이미 적힌 node는 그대로 둔다. 이어서 실행해도 처음 실행한 때의 값이 남는다.
    """
    info = json.loads(path.read_text(encoding="utf-8"))
    recorded = info["agent"].setdefault("llm_inputs", {})
    added = {node: value for node, value in nodes.items() if node not in recorded}
    if added:
        recorded.update(added)
        path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evaluation.agent.agent_run", description=__doc__.split("\n\n")[0])
    parser.add_argument("--run", help="실험 이름. 기본은 RFP_CONFIG_FILE로 고른 실험설정 파일 이름이고, 실행할 때는 그 이름과 같아야 한다")
    parser.add_argument("--changed", default="5단계 그래프 베이스라인", help="이 실험에서 바꾼 것 한 줄(compare 표에 나옴)")
    parser.add_argument("--questions", type=Path,
                        help="질문셋 JSON 파일 경로. 새로 실행할 때는 꼭 준다. --resume, --summarize는 run_info.json에 적힌 파일을 쓴다")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--limit", type=int, help="N문항만. 질문셋의 유형을 돌아가며 고른다(V1은 F, S, M, N, C)")
    selection.add_argument("--qid", action="append", help="이 문항만(반복 가능). 예: --qid V0-F-01")
    parser.add_argument("--recursion-limit", type=int, default=DEFAULT_RECURSION_LIMIT,
                        help=f"그래프 step 한도(기본 {DEFAULT_RECURSION_LIMIT})")
    parser.add_argument("--resume", action="store_true", help="이미 있는 agent/ 폴더에서 끝내지 않은 문항만 이어서 실행")
    parser.add_argument("--yes", action="store_true", help="비용 확인을 묻지 않고 진행")
    parser.add_argument("--summarize", action="store_true",
                        help="LLM을 부르지 않고 agent_records.jsonl로 agent_summary.json만 다시 만든다")
    return parser


def _choose(questions: dict[str, Question], args) -> list[Question]:
    if args.qid:
        unknown = [qid for qid in args.qid if qid not in questions]
        if unknown:
            raise EvalInputError(f"질문셋에 없는 qid입니다: {', '.join(unknown)}")
        return [questions[qid] for qid in dict.fromkeys(args.qid)]
    if args.limit is not None and args.limit < 1:
        raise EvalInputError("--limit은 1 이상이어야 합니다")
    return [questions[qid] for qid in select_qids(questions, args.limit)]


def _questions_path(args, paths: RunPaths, data_dir: Path) -> Path:
    """이번 실행의 질문셋 파일. 이어서 할 때 --questions를 생략하면 처음 실행한 파일을 쓴다."""
    path = args.questions
    if path is None and args.resume and paths.run_info.is_file():
        path = run_question_path(data_dir, load_run_info(paths.run_info))
    if path is None:
        raise EvalInputError("질문셋 파일을 --questions로 주세요. 예: --questions data/evaluation/v0/v0_questions_50.json")
    if not path.is_file():
        raise EvalInputError(f"질문셋 파일이 없습니다: {path}")
    return path


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def _check_documents(session_factory, questions: list[Question]) -> None:
    """정답 근거의 공고가 documents 테이블에, 고객사가 clients 테이블에 없으면 도구가 찾지 못하므로 시작하지 않는다.

    에이전트 질문셋의 근거는 공고({doc_id, ...})이거나 고객사 프로필({client_id, field, ...})이다.
    """
    from src.db import crud

    evidence = [item for q in questions for item in q.evidence]
    needed = sorted({item["doc_id"] for item in evidence if item.get("doc_id")})
    clients = sorted({item["client_id"] for item in evidence if item.get("client_id")})
    async with session_factory() as session:
        found = {document.doc_id for document in await crud.get_documents(session, needed)}
        found_clients = {client.client_id for client in await crud.get_clients(session, clients)} if clients else set()
    missing_clients = [client_id for client_id in clients if client_id not in found_clients]
    if missing_clients:
        raise ConfigurationError(
            f"정답 근거의 고객사 {len(missing_clients)}곳이 clients 테이블에 없습니다: {', '.join(missing_clients[:10])}. "
            "python -m src load-clients로 고객사 프로필 CSV를 적재하세요."
        )
    missing = [doc_id for doc_id in needed if doc_id not in found]
    if missing:
        raise ConfigurationError(
            f"정답 근거의 공고 {len(missing)}건이 documents 테이블에 없습니다: {', '.join(missing[:10])}. "
            "python -m src load-documents로 metadata CSV를 적재하세요."
        )


async def run(args, *, input_fn: Callable[[str], str] = input, llm: BaseChatModel | None = None,
              retriever: Retriever | None = None) -> int:
    """llm, retriever는 테스트에서 가짜를 넣을 때만 준다. 없으면 설정 파일대로 실제 LLM과 Chroma 색인을 쓴다."""
    from src.db.database import check_connection, create_engine, create_session_factory
    from src.main import build_agent_graph

    settings = load_settings()
    name = args.run if args.run is not None else settings.config_file.stem
    try:
        paths = run_paths(settings.data_dir, name, runs.AGENT)
    except ValueError as error:
        raise EvalInputError(str(error)) from None
    if args.summarize:
        if not (paths.dir / RECORDS_FILE).is_file():
            raise EvalInputError(f"기록 파일이 없습니다: {paths.dir / RECORDS_FILE}")
        print(format_summary(write_summary(paths.dir, settings)))
        return 0
    if name != settings.config_file.stem:
        # 이름과 다른 설정으로 돌리면 그 이름의 폴더에 엉뚱한 설정의 결과가 남는다.
        raise EvalInputError(f"--run {name}이(가) 실험설정 파일 {settings.config_file.name}과 다릅니다. "
                             f"RFP_CONFIG_FILE=configs/{name}.toml로 실행하세요.")
    if settings.database_url is None:
        raise ConfigurationError("RFP_DATABASE_URL이 없습니다. Docker의 db에 연결하는 주소를 .env에 넣으세요.")
    if args.recursion_limit < 2:
        raise EvalInputError("--recursion-limit은 2 이상이어야 합니다")
    check_tracing_off(os.environ, dotenv_values(PROJECT_ROOT / ".env"))

    questions_path = _questions_path(args, paths, settings.data_dir)
    questions = load_questions(questions_path)
    question_set = question_set_version(questions_path)
    question_data = {
        "path": recorded_question_path(settings.data_dir, questions_path),
        "sha256": _file_sha256(questions_path),
        "count": len(questions),
    }
    chosen = _choose(questions, args)
    done: set[str] | None = None
    kinds = set(TOOL_KINDS.values())
    for question in chosen:
        # 앞 대화 형식이나 도구 종류가 틀린 문항은 LLM을 부르기 전에 알린다.
        to_messages(question)
        unknown = [kind for kind in question.expected_tools or () if kind not in kinds]
        if unknown:
            raise EvalInputError(f"질문셋의 {question.qid}: expected_tools에 없는 도구 종류입니다: {', '.join(unknown)}. "
                                 f"쓸 수 있는 값: {', '.join(sorted(kinds))}")
    if paths.dir.exists() and any(paths.dir.iterdir()):
        if not args.resume:
            raise EvalInputError(f"에이전트 결과가 이미 있습니다: {paths.dir}. 이어서 하려면 --resume, "
                                 "바꾼 것이 있으면 새 번호로 실험설정 파일을 만드세요(docs/experiment-naming.md).")
        first_run = load_run_info(paths.run_info).raw
        recorded = first_run.get("question_data") or {}
        if recorded.get("sha256") != question_data["sha256"]:
            # 한 폴더에 서로 다른 질문셋의 답변이 섞이면 채점과 요약을 할 수 없다.
            raise EvalInputError(f"처음 실행한 질문셋({recorded.get('path')})과 다른 파일이거나 그 뒤에 내용이 바뀌었습니다: {questions_path}. "
                                 "다른 질문셋으로 재려면 새 번호로 실험설정 파일을 만드세요(docs/experiment-naming.md).")
        parent = (first_run.get("retrieval") or {}).get("parent_child")
        # [parent_child]를 넣거나 뺀 설정은 아래의 keep_setting이 막는다. 여기서는 경로가 같고 내용만 바뀐 파일을 찾는다.
        if parent and settings.parent_child is not None:
            parent_path = require_parent_chunk_file(settings)
            if _file_sha256(parent_path) != parent["parent_sha256"]:
                raise EvalInputError(f"처음 실행할 때의 parent 청크 파일과 내용이 다릅니다: {parent_path}"
                                     "(run_info.json의 retrieval.parent_child.parent_sha256). 처음 실행한 파일을 되돌리거나, "
                                     "바뀐 파일로 재려면 새 번호로 실험설정 파일을 만드세요(docs/experiment-naming.md).")
        done = answered_qids(paths.dir / RECORDS_FILE)
        chosen = [q for q in chosen if q.qid not in done]
    if not chosen:
        print("실행할 문항이 없습니다.")
        return 0

    engine = create_engine(settings.database_url)
    client = None
    try:
        await check_connection(engine)
        session_factory = create_session_factory(engine)
        await _check_documents(session_factory, chosen)
        index = None
        if retriever is None:
            from src.retrieval.factory import open_index
            from src.vectorstore.chroma import create_client

            client = create_client(settings.chroma_host or "localhost", settings.chroma_port)
            retriever, spec = open_index(settings, client)
            index = {"collection": spec.name, "structure_sha256": spec.source_sha256, "chunk_count": spec.chunk_count}
        recorder = RecordingRetriever(ScopedRetriever(retriever, question_set))
        today = QuestionDate()
        graph = build_agent_graph(InMemorySaver(), scoped_session_factory(session_factory, question_set),
                                  settings, recorder, llm=llm, today=today)

        print(f"질문셋 {question_set}의 문항 {len(chosen)}개를 {settings.llm.provider}/{settings.llm.model}로 실행합니다. "
              f"실제 LLM과 임베딩을 부르므로 비용이 듭니다(반복 한도 {args.recursion_limit} step).")
        if not args.yes and input_fn("진행할까요? (y/N) ").strip().lower() != "y":
            print("취소했습니다.")
            return 0
        try:
            # 검색 평가, 생성 베이스라인과 같은 사본을 쓴다. 결과가 나온 뒤 설정을 고쳤으면 LLM을 부르기 전에 멈춘다.
            runs.keep_setting(settings.config_file, paths.dir.parent)
        except ValueError as error:
            raise EvalInputError(str(error)) from None
        paths.dir.mkdir(parents=True, exist_ok=True)
        if done is not None:
            dropped = drop_unrecorded_answers(paths.answers, done)
            if dropped:
                print(f"{paths.answers.name}에서 기록({RECORDS_FILE})이 없는 답변 {dropped}줄을 지웠습니다. 그 문항은 다시 풉니다.")
        if not paths.run_info.is_file():
            info = build_run_info(name, args.changed, settings, question_set=question_set, question_data=question_data,
                                  index=index, recursion_limit=args.recursion_limit)
            paths.run_info.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        node_inputs = NodeInputRecorder()
        try:
            await run_questions(graph, recorder, chosen, paths, model=settings.llm.model,
                                recursion_limit=args.recursion_limit, today=today, node_inputs=node_inputs)
        finally:
            # 중간에 멈춰도 그때까지 부른 node의 입력은 남긴다.
            add_llm_inputs(paths.run_info, node_inputs.nodes)
    finally:
        if client is not None:
            client.close()
        await engine.dispose()
    summary = write_summary(paths.dir, settings)
    print(format_summary(summary))
    print(f"{paths.dir} · {summary['overall']['questions']}문항 기록. "
          f"채점: python -m evaluation.generation score --run {name} --target {runs.AGENT}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return asyncio.run(run(args))
    except (ConfigurationError, EvalInputError, IndexUnavailable, RunStopped) as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
