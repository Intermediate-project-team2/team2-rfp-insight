"""agent_records.jsonl로 숫자만 든 요약(agent_summary.json)을 만든다. LLM을 부르지 않으므로 비용이 없다.

- 효율: 문항마다 도구 호출 수, 검색 수, LLM 호출 수, 토큰, 시간
- 실패: 오류 종류(반복 한도, 답변 형식 오류 등)별 문항 수
- 다시 쓰기: answer가 출처가 틀려 답변을 다시 쓴 문항 수와 틀린 종류
- 출처: 출처가 있는 답변 비율, quote가 있는 출처 비율, 정답 근거와 문서·쪽이 맞는 출처 비율
- 검색: 에이전트가 실제로 검색한 chunk에 정답 근거가 있었는지, 첫 검색만으로는 얼마나 찾았는지, metadata까지 더하면 얼마나 찾았는지. 질문셋의 검색 라벨과 청크 파일이 있을 때만 계산한다
- 실패 원인: 채점 결과(judgments.jsonl)가 있으면 실패한 문항을 "근거를 찾았는데 실패", "근거를 못 찾음", "못 찾았고 검색도 하지 않음"으로 나눈다
- 근거 발견: 정답 근거의 인용문이 LLM이 받은 자료(answers.jsonl의 contexts)에 있는지, 고객사 프로필을 받았는지. 검색 라벨이 없는 질문셋에서 검색 지표 대신 계산한다

에이전트 질문셋(문항에 expected_tools가 있음, data/evaluation/agent/README.md)에서는 아래도 계산한다.
- 도구 선택: 필수 도구 종류를 모두 불렀는지, 정답 근거의 공고와 고객사를 찾았는지, 오류 호출, 같은 호출 반복, 도구가 필요 없는 문항의 호출 수
- 행동: 기대 행동(answer, abstain, ask_user) × 채점 모델이 판단한 실제 행동의 표, 결론(첫 key_facts)을 맞힌 비율
- 토큰: agent 호출당 입력 토큰, 성공 1건당 토큰, 실패한 문항에 쓴 토큰 비율, 여러 도구 문항(MT)과 단순 문항의 비
- 시나리오별(R, C, P, T) 요약

요약에는 숫자와 설정만 넣는다. 질문, 답변, 검색어, 원문은 넣지 않는다.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean, median

from src.config import Settings
from src.retrieval.contract import RetrievedChunk

from ..generation.files import (
    load_answers,
    load_judgments,
    load_overrides,
    load_questions,
    load_run_info,
    read_appended_jsonl,
    run_question_path,
)
from ..generation.schema import CATEGORY_ORDER, EvalInputError, Question
from ..generation.summary import current_judgments

RECORDS_FILE = "agent_records.jsonl"
SUMMARY_FILE = "agent_summary.json"
# 에이전트 질문셋에서 도구를 한 번 쓰거나 쓰지 않는 유형. 여러 도구 문항(MT)과 비교하는 기준이다.
MULTI_TOOL_CATEGORY = "MT"
# 도구를 쓰지 않아야 하는 유형(인사, 기능 문의). expected_tools가 빈 목록인 것은 "필수 도구가 없다"는 뜻이라 되묻기 문항에도 있다.
NO_TOOL_CATEGORY = "NT"
SIMPLE_CATEGORIES = ("SS", "SC", "SR", "NT")
BEHAVIORS = ("answer", "abstain", "ask_user")
# 정답 인용의 금액 표기: "77,241,000원", "773,801천원", "210백만원", "￦195,030,000". 공백은 미리 없앤다.
_AMOUNT = re.compile(r"(\d[\d,]*)(천|백만|억|)원|[￦₩](\d[\d,]*)")
_UNITS = {"": 1, "천": 10**3, "백만": 10**6, "억": 10**8}


def load_records(path: Path) -> list[dict]:
    """agent_records.jsonl이나 answers.jsonl의 줄들. 쓰다가 멈춰 마지막 줄만 깨졌으면 그 줄은 알리고 버린다."""
    records, broken = read_appended_jsonl(path)
    if broken is not None:
        print(f"경고: {path.name}의 마지막 줄({broken}번째)이 깨져 있어 무시했습니다. "
              "그 문항은 --resume으로 다시 풉니다.", file=sys.stderr)
    return [record for _, record in records]


def _distribution(values: list[float | int | None]) -> dict:
    known = [value for value in values if value is not None]
    if not known:
        return {"count": 0, "mean": None, "median": None, "max": None, "total": None}
    return {
        "count": len(known),
        "mean": round(fmean(known), 2),
        "median": median(known),
        "max": max(known),
        "total": round(sum(known), 3),
    }


def _ratio(numerator: int, denominator: int) -> dict:
    return {"rate": round(numerator / denominator, 3) if denominator else None, "count": numerator, "of": denominator}


def _tokens(record: dict, kind: str) -> int | None:
    values = [call[kind] for call in record["llm_calls"] if call.get(kind) is not None]
    return sum(values) if values else None


def _total_tokens(record: dict) -> int | None:
    values = [value for value in (_tokens(record, "input_tokens"), _tokens(record, "output_tokens")) if value is not None]
    return sum(values) if values else None


def efficiency(records: list[dict]) -> dict:
    """문항마다 몇 번 부르고 얼마나 썼는지. 도구 호출 한도(6단계 Case 12)를 정할 때의 근거다."""
    by_tool = Counter(call["name"] for record in records for call in record["tool_calls"])
    by_node: dict[str, dict] = {}
    for record in records:
        for call in record["llm_calls"]:
            node = by_node.setdefault(call.get("node") or "unknown", {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            node["calls"] += 1
            node["input_tokens"] += call.get("input_tokens") or 0
            node["output_tokens"] += call.get("output_tokens") or 0
    return {
        "questions": len(records),
        "answered": sum(record["result_type"] == "answer" for record in records),
        "errors": dict(Counter(record["error_kind"] for record in records if record["error_kind"])),
        "tool_calls": _distribution([len(record["tool_calls"]) for record in records]),
        "tool_calls_by_name": dict(by_tool),
        "searches": _distribution([len(record["searches"]) for record in records]),
        "llm_calls": _distribution([len(record["llm_calls"]) for record in records]),
        "llm_calls_by_node": by_node,
        "input_tokens": _distribution([_tokens(record, "input_tokens") for record in records]),
        "output_tokens": _distribution([_tokens(record, "output_tokens") for record in records]),
        "latency_sec": _distribution([record["latency_sec"] for record in records]),
    }


def answer_rewrites(records: list[dict]) -> dict:
    """answer가 출처가 틀려 다시 쓴 횟수. 출처 검증(6단계 verify, Case 13)이 얼마나 필요한지의 근거다.

    recovered는 다시 써서 저장된 문항, failed는 두 번 다 틀려 답변 형식 오류로 끝난 문항이다.
    """
    rewritten = [record for record in records if record.get("rejected_drafts")]
    kinds = Counter(draft["kind"] for record in rewritten for draft in record["rejected_drafts"])
    return {
        "questions_rewritten": _ratio(len(rewritten), len(records)),
        "recovered": sum(record["error_kind"] is None for record in rewritten),
        "failed": sum(record["error_kind"] == "answer_format" for record in rewritten),
        "rejected_drafts": sum(kinds.values()),
        "rejected_by_kind": dict(kinds),
    }


def citation_quality(records: list[dict], questions: dict[str, Question], aliases: dict[str, str]) -> dict:
    """출처가 근거 인용의 핵심이므로 코드로 센다. 쪽은 출처의 쪽이 정답 근거의 쪽과 같을 때만 맞은 것으로 본다.

    출처의 쪽은 사용자에게 보이는 값이다. answer node(build_citations)가 quote가 있는 쪽으로 적고, 찾지 못하면 chunk의 시작 쪽을 적는다.
    chunk의 쪽 범위로 넓혀 비교하지 않는다. 같은 chunk 안에서도 인용한 쪽에 따라 기준이 달라지기 때문이다.
    V1 정답 근거는 대부분 쪽이 비어 있다(page: null). 인용한 공고의 정답 근거에 쪽이 모두 적혀 있을 때만 쪽을 대조한다.
    공고가 틀린 출처는 citation_doc_in_evidence에서 세므로 쪽 대조에서는 뺀다.
    """

    def canonical(doc_id: str) -> str:
        return aliases.get(doc_id, doc_id)

    answered = cited_answers = citations = with_quote = 0
    doc_checked = doc_matched = page_checked = page_matched = client_checked = client_matched = 0
    no_answer_citations: list[int] = []
    for record in records:
        if record["result_type"] != "answer":
            continue
        question = questions[record["qid"]]
        cited = record["citations"]
        if question.must_refuse:
            no_answer_citations.append(len(cited))
            continue
        if question.must_ask or question.expected_tools == ():
            # 되묻는 답과 앞 대화만으로 하는 답에는 출처가 없는 것이 맞으므로 세지 않는다.
            continue
        answered += 1
        cited_answers += bool(cited)
        citations += len(cited)
        with_quote += sum(citation["quote"] is not None for citation in cited)
        if not question.evidence:
            continue
        # 에이전트 질문셋의 근거는 공고({doc_id, page, quote})이거나 고객사 프로필({client_id, field, quote})이다.
        evidence = [(canonical(e["doc_id"]), e.get("page")) for e in question.evidence if e.get("doc_id")]
        evidence_clients = {(e["client_id"], e["field"]) for e in question.evidence if e.get("client_id")}
        evidence_docs = {doc for doc, _ in evidence}
        docs_without_page = {doc for doc, page in evidence if page is None}
        for citation in cited:
            if citation.get("client_id") is not None:
                client_checked += 1
                client_matched += (citation["client_id"], citation["field"]) in evidence_clients
                continue
            if citation["doc_id"] is None:
                continue
            doc = canonical(citation["doc_id"])
            doc_checked += 1
            doc_matched += doc in evidence_docs
            if citation["page"] is None or doc not in evidence_docs or doc in docs_without_page:
                continue
            page_checked += 1
            page_matched += (doc, citation["page"]) in evidence
    return {
        "answers_with_citation": _ratio(cited_answers, answered),
        "citations_with_quote": _ratio(with_quote, citations),
        "citation_doc_in_evidence": _ratio(doc_matched, doc_checked),
        "citation_page_in_evidence": _ratio(page_matched, page_checked),
        # 고객사 프로필을 가리킨 출처가 정답 근거와 같은 고객사, 같은 종류(자격·실적·인력)인지
        "citation_client_in_evidence": _ratio(client_matched, client_checked),
        "no_answer_citations": _distribution(no_answer_citations),
    }


def searched_chunks(record: dict, *, first_only: bool = False) -> list[dict]:
    """에이전트가 이 문항에서 검색한 chunk를 처음 받은 순서대로, 겹치지 않게.

    first_only면 첫 검색만 본다. LLM이 한 번에 함께 부른 검색(turn이 같음)은 모두 첫 검색으로 친다.
    """
    searches = record["searches"]
    if first_only and searches:
        first = min(search["turn"] for search in searches)
        searches = [search for search in searches if search["turn"] == first]
    seen: dict[str, dict] = {}
    for search in searches:
        for hit in search["hits"]:
            seen.setdefault(hit["chunk_id"], hit)
    return list(seen.values())


def _compact(text: str) -> str:
    return "".join(text.split())


def quoted_in_metadata(quote: str, metadata: dict) -> bool:
    """정답 인용이 metadata 도구가 준 예산이나 사업기간과 같은 내용인지.

    예산은 인용에 같은 금액이 있을 때, 기간은 metadata의 기간 문구가 인용 안에 그대로 있을 때만 같다고 본다.
    """
    text = _compact(quote)
    amounts = {int((won or symbol).replace(",", "")) * _UNITS[unit] for won, unit, symbol in _AMOUNT.findall(text)}
    if metadata["budget_krw"] is not None and metadata["budget_krw"] in amounts:
        return True
    duration = _compact(metadata["duration_text"] or "")
    return bool(duration) and duration in text


def _evidence_found(case, match, metadata: list[dict], lookup) -> float | None:
    """검색이나 metadata에서 찾은 필수 근거의 비율. 인용 위치를 확인해야 하는 근거가 남으면 None."""
    citations = {}
    for index, rank in match.citation_ranks.items():
        citation = case.evidence[index]
        in_metadata = any(lookup.canonical(value["doc_id"]) == lookup.canonical(citation.doc_id)
                          and quoted_in_metadata(citation.quote, value) for value in metadata)
        if index in match.review and not in_metadata:
            return None
        citations[index] = in_metadata or rank is not None
    groups = case.label.evidence_groups
    if not groups:
        return None
    return sum((any if group.match_type == "any" else all)(citations[i] for i in group.evidence_indices)
               for group in groups) / len(groups)


def match_searches(records: list[dict], dataset, lookup, *, first_only: bool = False) -> tuple[dict, dict]:
    """qid → 에이전트가 검색한 chunk 전체(first_only면 첫 검색만)를 정답 근거와 대조한 점수(evaluation/retrieval/scoring.py의 QuestionScore)와,
    qid → metadata에서 찾은 것까지 더한 근거 비율.

    K는 그 문항에서 검색한 chunk 수다. 라벨상 검색으로 채점하지 않는 문항(문서에 없음 등)은 넣지 않는다.
    검색 평가(evaluation.retrieval.experiment)는 질문으로 한 번만 검색하지만, 여기서는 에이전트가 고른 질의와 범위로 부른 검색을 모두 합친다.
    """
    from ..retrieval.matching import match_results
    from ..retrieval.scoring import score_question

    cases = {case.qid: case for case in dataset.cases}
    scores, found = {}, {}
    for record in records:
        case = cases.get(record["qid"])
        if case is None or case.exclusion:
            continue
        # 대조는 원본 청크(lookup)의 본문으로 하므로 text는 비워 둔다.
        hits = [
            RetrievedChunk(chunk_id=h["chunk_id"], doc_id=h["doc_id"], text="",
                           page_start=h["page_start"], page_end=h["page_end"], score=h["score"])
            for h in searched_chunks(record, first_only=first_only)
        ]
        k = max(1, len(hits))
        match = match_results(case, hits, lookup, document_candidates=k)
        scores[record["qid"]] = score_question(record["qid"], match, k)
        found[record["qid"]] = _evidence_found(case, match, record["metadata"], lookup)
    return scores, found


def retrieval_quality(records: list[dict], scores: dict, first_scores: dict, found: dict) -> dict:
    """문항마다 같은 가중치. 점수가 없는 문항(인용 위치 검토 필요 등)은 그 지표의 분모에서만 뺀다.

    본문을 한 번도 검색하지 않은 문항(metadata만으로 답함 등)은 검색 성능이 아니므로 빼고 not_searched로 센다.
    evidence_found만 이 문항까지 넣고, metadata에서 찾은 근거도 찾은 것으로 친다.
    """
    labeled = [record for record in records if record["qid"] in scores]
    searched = [record for record in labeled if record["searches"]]
    group = [scores[record["qid"]] for record in searched]
    first = [first_scores[record["qid"]] for record in searched]

    def average(values) -> dict:
        known = [value for value in values if value is not None]
        return {"mean": round(fmean(known), 3) if known else None, "count": len(known)}

    return {
        "scored": len(group),
        "not_searched": len(labeled) - len(searched),
        "evidence_found": average(found[record["qid"]] for record in labeled),
        "first_search_recall": average(score.evidence_recall for score in first),
        "evidence_recall": average(score.evidence_recall for score in group),
        "evidence_all_found": average(None if score.evidence_recall is None else float(score.evidence_recall == 1)
                                      for score in group),
        "document_hit_rate": average(score.document_hit for score in group),
        "first_searched_chunks": _distribution([len(searched_chunks(record, first_only=True)) for record in searched]),
        "searched_chunks": _distribution([len(searched_chunks(record)) for record in searched]),
    }


def failure_causes(records: list[dict], judgments: dict[str, dict], found: dict,
                   questions: dict[str, Question] | None = None) -> dict:
    """채점에서 실패한 문항을 나눈다. 필수 근거를 검색이나 metadata에서 모두 찾았는데 실패했으면 생성 쪽, 못 찾았으면 검색 쪽이다.

    근거를 못 찾았는데 본문을 검색하지도 않았으면 도구 선택 쪽이므로 따로 센다(failed_without_search).
    에이전트 질문셋(expected_tools가 있는 문항)은 도구 선택 → 근거 찾기 → 판단·생성 순서로 본다.
    필수 도구 종류를 안 불렀으면 failed_missing_tool, 불렀는데 근거를 다 받지 못했으면 failed_without_evidence,
    근거를 다 받았거나 근거가 필요 없는 문항이면 failed_with_evidence다.
    """
    counts = Counter()
    for record in records:
        judgment = judgments.get(record["qid"])
        if judgment is None or judgment.get("success") is not False:
            continue
        counts["failed"] += 1
        question = (questions or {}).get(record["qid"])
        agent_question = question is not None and question.expected_tools is not None
        rate = found.get(record["qid"])
        if agent_question and missing_tools(record, question):
            counts["failed_missing_tool"] += 1
        elif agent_question and not question.evidence:
            counts["failed_with_evidence"] += 1
        elif rate is None:
            counts["failed_unlabeled"] += 1
        elif rate == 1:
            counts["failed_with_evidence"] += 1
        elif not record["searches"] and not agent_question:
            counts["failed_without_search"] += 1
        else:
            counts["failed_without_evidence"] += 1
    return dict(counts)


def _ok_kinds(record: dict) -> set[str]:
    """오류 없이 끝난 호출의 도구 종류(notices, retrieve, clients, calculate). evaluation/agent/agent_run.py가 호출마다 적는다."""
    return {call["kind"] for call in record["tool_calls"] if call["status"] == "ok" and call.get("kind")}


def missing_tools(record: dict, question: Question) -> list[str]:
    """필수 도구 종류(expected_tools) 중 한 번도 오류 없이 부르지 못한 것."""
    called = _ok_kinds(record)
    return [kind for kind in question.expected_tools or () if kind not in called]


def _targets_found(record: dict, question: Question, canonical) -> bool | None:
    """정답 근거의 공고와 고객사가 도구 인자나 결과에 모두 나왔는지. 근거가 없는 문항은 None."""
    docs = {canonical(e["doc_id"]) for e in question.evidence if e.get("doc_id")}
    clients = {e["client_id"] for e in question.evidence if e.get("client_id")}
    if not docs and not clients:
        return None
    seen_docs = {canonical(value["doc_id"]) for value in record["metadata"]}
    seen_docs |= {canonical(hit["doc_id"]) for search in record["searches"] for hit in search["hits"]}
    for call in record["tool_calls"]:
        doc_ids = call["args"].get("doc_ids") if isinstance(call["args"], dict) else None
        seen_docs |= {canonical(doc_id) for doc_id in doc_ids or [] if isinstance(doc_id, str)}
    seen_clients = {client["client_id"] for client in record.get("clients", [])}
    return docs <= seen_docs and clients <= seen_clients


def tool_selection(records: list[dict], questions: dict[str, Question], aliases: dict[str, str]) -> dict | None:
    """에이전트 질문셋의 도구 선택. expected_tools가 있는 문항만 본다. 그런 문항이 없으면 None.

    - required_tools_called: 필수 도구 종류를 모두 오류 없이 부른 문항
    - targets_found: 정답 근거의 공고와 고객사를 모두 찾은 문항(근거가 있는 문항만)
    - extra_calls_by_kind: 필수가 아닌 종류를 부른 호출 수. 실패가 아니라 효율로 본다
    - duplicate_calls: 같은 문항에서 이름과 인자가 같은 호출을 다시 한 횟수
    - no_tool_questions: 도구를 쓰지 않아야 하는 유형(NT)에서 도구를 부르지 않은 문항과 호출 수
    """

    def canonical(doc_id: str) -> str:
        return aliases.get(doc_id, doc_id)

    group = [record for record in records if questions[record["qid"]].expected_tools is not None]
    if not group:
        return None
    complete = with_targets = targets = with_error = duplicates = 0
    missing, extra, errors = Counter(), Counter(), Counter()
    no_tool: list[int] = []
    for record in group:
        question = questions[record["qid"]]
        absent = missing_tools(record, question)
        complete += not absent
        missing.update(absent)
        found = _targets_found(record, question, canonical)
        if found is not None:
            with_targets += 1
            targets += found
        seen: set[tuple[str, str]] = set()
        failed = [call for call in record["tool_calls"] if call["status"] == "error"]
        with_error += bool(failed)
        errors.update(call["name"] for call in failed)
        for call in record["tool_calls"]:
            key = (call["name"], json.dumps(call["args"], ensure_ascii=False, sort_keys=True))
            duplicates += key in seen
            seen.add(key)
            if call.get("kind") not in question.expected_tools:
                extra[call.get("kind") or "unknown"] += 1
        if record["category"] == NO_TOOL_CATEGORY:
            no_tool.append(len(record["tool_calls"]))
    return {
        "questions": len(group),
        "required_tools_called": _ratio(complete, len(group)),
        "missing_by_kind": dict(missing),
        "targets_found": _ratio(targets, with_targets),
        "extra_calls_by_kind": dict(extra),
        "questions_with_error_call": with_error,
        "error_calls_by_name": dict(errors),
        "duplicate_calls": duplicates,
        "no_tool_questions": {
            "without_tool": _ratio(sum(count == 0 for count in no_tool), len(no_tool)),
            "tool_calls": _distribution(no_tool),
        },
    }


def evidence_checks(records: list[dict], questions: dict[str, Question], contexts: dict[str, list[dict]],
                    aliases: dict[str, str]) -> dict[str, list[tuple[str, bool]]]:
    """qid → 정답 근거마다 (종류, LLM이 받았는지). 검색 라벨 없이 질문셋의 evidence만으로 본다.

    - notice_quote: 인용문이 그 공고의 자료(검색한 chunk, metadata)에 있는지. 공백을 지우고 대조한다.
      인용문이 chunk 두 개에 걸쳐 있으면 받았어도 못 찾은 것으로 나온다
    - notice_metadata: 인용문이 없는 근거(공고의 metadata 값). 그 공고를 metadata 도구로 받았는지
    - client: 그 고객사의 그 종류(자격·실적·인력·회사 기본값)를 받았는지
    """

    def canonical(doc_id: str) -> str:
        return aliases.get(doc_id, doc_id)

    checks: dict[str, list[tuple[str, bool]]] = {}
    for record in records:
        question = questions[record["qid"]]
        texts: dict[str, list[str]] = {}
        for context in contexts.get(record["qid"], []):
            texts.setdefault(canonical(context["doc_id"]), []).append(_compact(context["text"]))
        metadata = {canonical(value["doc_id"]): value for value in record["metadata"]}
        clients = {(client["client_id"], field) for client in record.get("clients", []) for field in client["fields"]}
        found: list[tuple[str, bool]] = []
        for evidence in question.evidence:
            if evidence.get("client_id"):
                found.append(("client", (evidence["client_id"], evidence["field"]) in clients))
                continue
            doc = canonical(evidence["doc_id"])
            if not evidence.get("quote"):
                found.append(("notice_metadata", doc in metadata))
                continue
            quote = _compact(evidence["quote"])
            in_metadata = doc in metadata and quoted_in_metadata(evidence["quote"], metadata[doc])
            found.append(("notice_quote", in_metadata or any(quote in text for text in texts.get(doc, []))))
        checks[record["qid"]] = found
    return checks


def evidence_quality(records: list[dict], checks: dict[str, list[tuple[str, bool]]]) -> dict:
    """근거가 있는 문항만. found는 문항마다 받은 근거의 비율의 평균, all_found는 근거를 모두 받은 문항이다."""
    rates = [fmean(found for _, found in checks[record["qid"]]) for record in records if checks[record["qid"]]]
    by_kind: dict[str, list[bool]] = {}
    for record in records:
        for kind, found in checks[record["qid"]]:
            by_kind.setdefault(kind, []).append(found)
    return {
        "questions": len(rates),
        "found": {"mean": round(fmean(rates), 3) if rates else None, "count": len(rates)},
        "all_found": _ratio(sum(rate == 1 for rate in rates), len(rates)),
        "by_kind": {kind: _ratio(sum(values), len(values)) for kind, values in by_kind.items()},
    }


def judged_behavior(records: list[dict], judgments: dict[str, dict], questions: dict[str, Question]) -> dict:
    """기대 행동 × 실제 행동의 표와, 결론을 맞힌 비율. 그래프는 늘 answer로 끝나므로 실제 행동은 채점 모델의 판단으로 정한다.

    실제 행동: 되물었으면(asked_user) ask_user, 정보가 없다고 했으면(refused) abstain, 그 밖에는 answer.
    생성 실패나 채점 못 함으로 판단이 없으면 none이다. no_answer는 abstain으로, correct_premise와 partial_answer는 answer로 센다.
    judge-v1의 채점 결과에는 asked_user가 없어 ask_user 칸이 늘 0이다.
    conclusion_correct: 에이전트 질문셋의 answer 문항 중 첫 key_facts(결론)를 말했고 must_not에 걸리지 않은 문항.
    """
    table = {expected: {actual: 0 for actual in (*BEHAVIORS, "none")} for expected in BEHAVIORS}
    concluded = correct = 0
    for record in records:
        judgment = judgments.get(record["qid"])
        if judgment is None:
            continue
        question = questions[record["qid"]]
        expected = "ask_user" if question.must_ask else "abstain" if question.must_refuse else "answer"
        verdict = judgment.get("verdict")
        if verdict is None:
            actual = "none"
        elif verdict.get("asked_user"):
            actual = "ask_user"
        else:
            actual = "abstain" if verdict["refused"] else "answer"
        table[expected][actual] += 1
        if expected == "answer" and question.expected_tools is not None and judgment.get("status") != "unscored":
            concluded += 1
            correct += verdict is not None and 1 in verdict["matched_key_facts"] and not verdict["must_not_hit"]
    return {"expected_vs_actual": table, "conclusion_correct": _ratio(correct, concluded)}


def token_use(records: list[dict], judgments: dict[str, dict] | None) -> dict:
    """토큰을 어디에 썼는지. 채점 결과가 없으면 성공·실패로 나누는 두 값은 None이다.

    - agent_input_tokens_per_call: agent node 호출 한 번의 입력 토큰. 도구 결과가 쌓일수록 커진다
    - tokens_per_success: 채점한 문항에 쓴 토큰(입력 + 출력)을 성공한 문항 수로 나눈 값. 실패한 문항에 쓴 토큰도 들어간다
    - failed_token_share: 채점한 문항에 쓴 토큰 중 실패한 문항에 쓴 비율
    """
    calls = [call for record in records for call in record["llm_calls"]
             if call.get("node") == "agent" and call.get("input_tokens") is not None]
    judged = [(record, judgments[record["qid"]].get("success")) for record in records
              if judgments and record["qid"] in judgments]
    spent = sum(_total_tokens(record) or 0 for record, success in judged if success is not None)
    failed = sum(_total_tokens(record) or 0 for record, success in judged if success is False)
    successes = sum(success is True for _, success in judged)
    return {
        "agent_input_tokens_per_call": round(fmean(call["input_tokens"] for call in calls)) if calls else None,
        "tokens_per_success": round(spent / successes) if successes else None,
        "failed_token_share": round(failed / spent, 3) if spent else None,
    }


def multi_tool_ratio(records: list[dict]) -> dict | None:
    """여러 도구 문항(MT)의 평균을 단순 문항(SS, SC, SR, NT)의 평균으로 나눈 값. 둘 중 하나가 없으면 None."""
    multi = [record for record in records if record["category"] == MULTI_TOOL_CATEGORY]
    simple = [record for record in records if record["category"] in SIMPLE_CATEGORIES]
    if not multi or not simple:
        return None

    def ratio(value) -> float | None:
        top = [value(record) for record in multi if value(record) is not None]
        bottom = [value(record) for record in simple if value(record) is not None]
        if not top or not bottom or not fmean(bottom):
            return None
        return round(fmean(top) / fmean(bottom), 2)

    return {
        "tool_calls": ratio(lambda record: len(record["tool_calls"])),
        "llm_calls": ratio(lambda record: len(record["llm_calls"])),
        "tokens": ratio(_total_tokens),
        "latency_sec": ratio(lambda record: record["latency_sec"]),
    }


def summarize(records: list[dict], questions: dict[str, Question], *, aliases: dict[str, str] | None = None,
              dataset=None, lookup=None, judgments: dict[str, dict] | None = None,
              contexts: dict[str, list[dict]] | None = None) -> dict:
    """전체, 유형별, 시나리오별 요약. dataset, lookup이 없으면 검색 지표는 null, judgments가 없으면 실패 원인과 행동은 null.

    contexts는 qid → LLM이 받은 자료(answers.jsonl의 contexts)다. 없거나 검색 라벨이 있으면 근거 발견(evidence)은 null이다.
    """
    aliases = aliases or {}
    scores = first_scores = found = None
    if dataset is not None and lookup is not None:
        scores, found = match_searches(records, dataset, lookup)
        first_scores, _ = match_searches(records, dataset, lookup, first_only=True)
    # 근거를 받았는지는 검색 라벨이 있으면 라벨로(retrieval), 없으면 인용문으로(evidence) 대조한다. 한 질문셋에 숫자가 둘이 되지 않게 한다.
    checks = None
    if scores is None and contexts is not None:
        checks = evidence_checks(records, questions, contexts, aliases)
    # 실패 원인을 나눌 때 쓰는 근거 비율
    found_for_causes = found
    if checks is not None:
        found_for_causes = {qid: fmean(ok for _, ok in items) for qid, items in checks.items() if items}

    def section(group: list[dict]) -> dict:
        return {
            **efficiency(group),
            "answer_rewrites": answer_rewrites(group),
            "citations": citation_quality(group, questions, aliases),
            "retrieval": retrieval_quality(group, scores, first_scores, found) if scores is not None else None,
            "evidence": evidence_quality(group, checks) if checks is not None else None,
            "tool_selection": tool_selection(group, questions, aliases),
            "tokens": token_use(group, judgments),
            "behavior": judged_behavior(group, judgments, questions) if judgments else None,
            "failure_causes": (failure_causes(group, judgments, found_for_causes or {}, questions)
                               if judgments else None),
        }

    by_category = {}
    # 정해 둔 유형을 먼저, 새 질문셋에만 있는 유형은 처음 나온 순서로 뒤에 둔다.
    for category in dict.fromkeys([*CATEGORY_ORDER, *(record["category"] for record in records)]):
        group = [record for record in records if record["category"] == category]
        if group:
            by_category[category] = section(group)
    by_scenario = {}
    for scenario in dict.fromkeys(questions[record["qid"]].scenario for record in records):
        if scenario is not None:
            by_scenario[scenario] = section([r for r in records if questions[r["qid"]].scenario == scenario])
    return {"overall": section(records), "by_category": by_category, "by_scenario": by_scenario,
            "multi_tool_ratio": multi_tool_ratio(records)}


def _load_retrieval_inputs(settings: Settings, question_set: str, questions_path: Path, run_info):
    """질문셋의 검색 라벨과 청크 파일이 모두 있을 때만 (dataset, lookup, aliases). 없으면 (None, None, aliases 또는 {}).

    검색 라벨은 V0, V1에만 있고 질문셋 파일과 같은 폴더에 둔다.
    검색 결과의 chunk_id가 있는 청크 파일이 실행할 때의 것과 다르면 멈춘다. run_info.json의 retrieval.structure_sha256과
    비교하고, parent-child 검색으로 실행한 기록은 retrieval.parent_child.parent_sha256과 비교한다.
    chunk_id는 청크 파일마다 같은 값을 다시 쓰므로, 다른 파일로 대조하면 오류 없이 틀린 검색 지표가 나온다.
    """
    from ..retrieval.chunk_lookup import ChunkLookup
    from ..retrieval.experiment import QUESTION_SETS

    # 검색 결과의 chunk_id가 있는 파일. parent-child 검색이면 child가 아니라 parent 파일이다.
    structure = settings.parent_chunk_file or settings.chunk_file
    if not structure.is_file():
        return None, None, {}
    from src.chunking.embedding_input import read_structure

    rows, sha256 = read_structure(structure)
    # 해시가 없는 기록(가짜 검색기로 만든 것, 이 칸이 생기기 전의 실행)은 비교하지 않는다.
    retrieval = run_info.raw.get("retrieval") or {}
    field, recorded = "retrieval.structure_sha256", retrieval.get("structure_sha256")
    if retrieval.get("parent_child"):
        # 이때 structure_sha256은 색인한 child 파일의 해시다. 요약은 child 파일을 읽지 않는다.
        field, recorded = "retrieval.parent_child.parent_sha256", retrieval["parent_child"]["parent_sha256"]
    if recorded is not None and recorded != sha256:
        raise EvalInputError(
            f"지금 설정({settings.config_file.name})의 청크 파일이 실험 {run_info.run_id}을(를) 실행할 때의 청크 파일과 다릅니다"
            f"(run_info.json의 {field}). 그 실험의 설정으로 실행하세요: "
            f"RFP_CONFIG_FILE=configs/{run_info.run_id}.toml")
    lookup = ChunkLookup(rows)
    if question_set not in QUESTION_SETS:
        return None, None, lookup.aliases
    _, files, load_cases = QUESTION_SETS[question_set]
    # 이름이 다른 파일은 V0, V1을 고친 사본일 수 있어 원본의 라벨과 짝짓지 않는다.
    if questions_path.name != files[0] or not all((questions_path.parent / name).is_file() for name in files):
        return None, None, lookup.aliases
    return load_cases(questions_path.parent), lookup, lookup.aliases


def _load_contexts(path: Path) -> dict[str, list[dict]] | None:
    """qid → LLM이 받은 자료. answers.jsonl은 agent_records.jsonl과 문항마다 함께 쓰는 파일이다."""
    if not path.is_file():
        return None
    return {row["qid"]: row["contexts"] for row in load_records(path)}


def _load_judgments(run_dir: Path, questions: dict[str, Question]) -> dict[str, dict]:
    """채점기의 요약(summary.json)이 쓰는 판정만 읽는다. 두 요약의 숫자가 갈리지 않게 같은 함수로 읽고 거른다.

    채점한 뒤 문항(채점 기준)이나 답변을 고쳤거나 overrides.jsonl과 맞지 않는 판정은 뺀다(summary.current_judgments).
    그 문항은 summary.json에서 "아직 채점 안 함"이고, 여기서도 실패 원인, 행동, 토큰의 성공·실패에 넣지 않는다.
    """
    path = run_dir / "judgments.jsonl"
    if not path.is_file():
        return {}
    judgments, warnings = load_judgments(path)
    for warning in warnings:
        print(f"경고: {warning}", file=sys.stderr)
    answers, _ = load_answers(run_dir / "answers.jsonl", questions)
    overrides = load_overrides(run_dir / "overrides.jsonl", questions)
    current = current_judgments(questions, answers, judgments, overrides)
    return {qid: judgment.to_dict() for qid, judgment in current.items()}


def write_summary(run_dir: Path, settings: Settings) -> dict:
    """실험 폴더의 agent_records.jsonl을 읽어 agent_summary.json을 쓰고 그 내용을 돌려준다. 질문셋은 run_info.json을 따른다."""
    run_info = load_run_info(run_dir / "run_info.json")
    questions_path = run_question_path(settings.data_dir, run_info)
    records = load_records(run_dir / RECORDS_FILE)
    questions = load_questions(questions_path)
    dataset, lookup, aliases = _load_retrieval_inputs(settings, run_info.question_set, questions_path, run_info)
    summary = summarize(records, questions, aliases=aliases, dataset=dataset, lookup=lookup,
                        judgments=_load_judgments(run_dir, questions),
                        contexts=_load_contexts(run_dir / "answers.jsonl"))
    summary["question_set"] = run_info.question_set
    summary["notes"] = {
        "retrieval": None if dataset is not None else "질문셋의 검색 라벨이나 청크 파일이 없어 계산하지 않음(검색 라벨은 V0, V1만 지원)",
        "failure_causes": None if summary["overall"]["failure_causes"] is not None else "지금 문항·답변과 맞는 채점 결과(judgments.jsonl)가 없어 계산하지 않음. score 뒤에 --summarize로 다시 만든다",
        "behavior": None if summary["overall"]["behavior"] is not None else "지금 문항·답변과 맞는 채점 결과(judgments.jsonl)가 없어 계산하지 않음. score 뒤에 --summarize로 다시 만든다",
        "tool_selection": None if summary["overall"]["tool_selection"] is not None else "문항에 expected_tools가 없는 질문셋이라 계산하지 않음",
    }
    (run_dir / SUMMARY_FILE).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def format_summary(summary: dict) -> str:
    """터미널에 보여 줄 유형별 한 줄 요약. 자세한 값은 agent_summary.json에 있다."""
    names = {"simple_fact": "단순 사실", "single_document": "문서 1개", "multi_document": "여러 문서",
             "not_in_document": "문서에 없음", "follow_up": "맥락 유지", "overall": "전체",
             "SS": "조회 한 번", "SC": "계산 한 번", "SR": "검색 한 번", "MT": "여러 도구", "AC": "되묻기",
             "AB": "근거 없음", "NT": "도구 없음"}

    def value(section: dict, *keys, scale: float = 1, digits: int = 1) -> str:
        current = section
        for key in keys:
            if current is None:
                return "-"
            current = current.get(key)
        return "-" if current is None else f"{current * scale:.{digits}f}"

    lines = ["유형 | 문항 | 오류 | 다시 씀 | 도구 평균/최대 | LLM 평균 | 입력/출력 토큰 평균 | 시간 평균(초) | 출처 쪽 일치 | 근거 첫 검색/전체 검색/metadata 포함"]
    for key, section in [*summary["by_category"].items(), ("overall", summary["overall"])]:
        errors = sum(section["errors"].values())
        lines.append(" | ".join([
            names.get(key, key), str(section["questions"]), str(errors),
            str(section["answer_rewrites"]["questions_rewritten"]["count"]),
            f"{value(section, 'tool_calls', 'mean')}/{value(section, 'tool_calls', 'max', digits=0)}",
            value(section, "llm_calls", "mean"),
            f"{value(section, 'input_tokens', 'mean', digits=0)}/{value(section, 'output_tokens', 'mean', digits=0)}",
            value(section, "latency_sec", "mean"),
            value(section, "citations", "citation_page_in_evidence", "rate", scale=100, digits=0) + "%",
            f"{value(section, 'retrieval', 'first_search_recall', 'mean', scale=100, digits=0)}"
            f"/{value(section, 'retrieval', 'evidence_recall', 'mean', scale=100, digits=0)}"
            f"/{value(section, 'retrieval', 'evidence_found', 'mean', scale=100, digits=0)}%",
        ]))
    overall = summary["overall"]

    def count(ratio: dict) -> str:
        return f"{ratio['count']}/{ratio['of']}"

    if overall.get("evidence") is not None and overall["evidence"]["questions"]:
        lines.append(f"근거 발견(인용문 대조): 모두 받은 문항 {count(overall['evidence']['all_found'])}, "
                     f"평균 {value(overall, 'evidence', 'found', 'mean', scale=100, digits=0)}%")
    tools = overall.get("tool_selection")
    if tools is not None:
        lines.append(f"도구 선택: 필수 도구를 모두 부른 문항 {count(tools['required_tools_called'])}, "
                     f"근거의 공고·고객사를 찾은 문항 {count(tools['targets_found'])}, "
                     f"오류 호출이 있는 문항 {tools['questions_with_error_call']}, 같은 호출 반복 {tools['duplicate_calls']}회, "
                     f"도구를 쓰지 않아야 하는 문항(NT) 중 부르지 않은 문항 {count(tools['no_tool_questions']['without_tool'])}")
    behavior = overall.get("behavior")
    if behavior is not None:
        rows = [f"{expected} → " + ", ".join(f"{actual} {n}" for actual, n in actuals.items() if n)
                for expected, actuals in behavior["expected_vs_actual"].items() if any(actuals.values())]
        lines.append("행동(기대 → 실제): " + " / ".join(rows))
    return "\n".join(lines)
