"""agent_records.jsonl로 숫자만 든 요약(agent_summary.json)을 만든다. LLM을 부르지 않으므로 비용이 없다.

- 효율: 문항마다 도구 호출 수, 검색 수, LLM 호출 수, 토큰, 시간
- 실패: 오류 종류(반복 한도, 답변 형식 오류 등)별 문항 수
- 다시 쓰기: answer가 출처가 틀려 답변을 다시 쓴 문항 수와 틀린 종류
- 출처: 출처가 있는 답변 비율, quote가 있는 출처 비율, 정답 근거와 문서·쪽이 맞는 출처 비율
- 검색: 에이전트가 실제로 검색한 chunk에 정답 근거가 있었는지, 첫 검색만으로는 얼마나 찾았는지, metadata까지 더하면 얼마나 찾았는지. 질문셋의 검색 라벨과 청크 파일이 있을 때만 계산한다
- 실패 원인: 채점 결과(judgments.jsonl)가 있으면 실패한 문항을 "근거를 찾았는데 실패", "근거를 못 찾음", "못 찾았고 검색도 하지 않음"으로 나눈다

요약에는 숫자와 설정만 넣는다. 질문, 답변, 검색어, 원문은 넣지 않는다.
"""

import json
import re
from collections import Counter
from pathlib import Path
from statistics import fmean, median

from src.config import Settings
from src.retrieval.contract import RetrievedChunk

from .generation.files import load_questions, load_run_info, run_question_path
from .generation.schema import CATEGORY_ORDER, Question

RECORDS_FILE = "agent_records.jsonl"
SUMMARY_FILE = "agent_summary.json"
# 정답 인용의 금액 표기: "77,241,000원", "773,801천원", "210백만원", "￦195,030,000". 공백은 미리 없앤다.
_AMOUNT = re.compile(r"(\d[\d,]*)(천|백만|억|)원|[￦₩](\d[\d,]*)")
_UNITS = {"": 1, "천": 10**3, "백만": 10**6, "억": 10**8}


def load_records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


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


def _cited_range(record: dict, doc_id: str, page: int, canonical) -> tuple[int, int]:
    """출처가 가리키는 chunk의 쪽 범위. 검색 결과에서 같은 문서, 같은 시작 쪽의 chunk를 찾는다. 없으면 그 쪽 하나."""
    ends = [hit["page_end"] for search in record["searches"] for hit in search["hits"]
            if canonical(hit["doc_id"]) == doc_id and hit["page_start"] == page]
    return page, max(ends, default=page)


def citation_quality(records: list[dict], questions: dict[str, Question], aliases: dict[str, str]) -> dict:
    """출처가 근거 인용의 핵심이므로 코드로 센다. 쪽은 출처 chunk의 쪽 범위 안에 정답 근거의 쪽이 있으면 맞은 것으로 본다.

    V1 정답 근거는 대부분 쪽이 비어 있다(page: null). 인용한 공고의 정답 근거에 쪽이 모두 적혀 있을 때만 쪽을 대조한다.
    공고가 틀린 출처는 citation_doc_in_evidence에서 세므로 쪽 대조에서는 뺀다.
    """

    def canonical(doc_id: str) -> str:
        return aliases.get(doc_id, doc_id)

    answered = cited_answers = citations = with_quote = 0
    doc_checked = doc_matched = page_checked = page_matched = 0
    no_answer_citations: list[int] = []
    for record in records:
        if record["result_type"] != "answer":
            continue
        question = questions[record["qid"]]
        cited = record["citations"]
        if question.expected_behavior == "no_answer":
            no_answer_citations.append(len(cited))
            continue
        answered += 1
        cited_answers += bool(cited)
        citations += len(cited)
        with_quote += sum(citation["quote"] is not None for citation in cited)
        evidence = [(canonical(e["doc_id"]), e.get("page")) for e in question.evidence]
        if not evidence:
            continue
        evidence_docs = {doc for doc, _ in evidence}
        docs_without_page = {doc for doc, page in evidence if page is None}
        for citation in cited:
            doc = canonical(citation["doc_id"])
            doc_checked += 1
            doc_matched += doc in evidence_docs
            if citation["page"] is None or doc not in evidence_docs or doc in docs_without_page:
                continue
            page_checked += 1
            start, end = _cited_range(record, doc, citation["page"], canonical)
            page_matched += any(d == doc and start <= p <= end for d, p in evidence)
    return {
        "answers_with_citation": _ratio(cited_answers, answered),
        "citations_with_quote": _ratio(with_quote, citations),
        "citation_doc_in_evidence": _ratio(doc_matched, doc_checked),
        "citation_page_in_evidence": _ratio(page_matched, page_checked),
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
    from .retrieval.matching import match_results
    from .retrieval.scoring import score_question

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


def failure_causes(records: list[dict], judgments: dict[str, dict], found: dict) -> dict:
    """채점에서 실패한 문항을 나눈다. 필수 근거를 검색이나 metadata에서 모두 찾았는데 실패했으면 생성 쪽, 못 찾았으면 검색 쪽이다.

    근거를 못 찾았는데 본문을 검색하지도 않았으면 도구 선택 쪽이므로 따로 센다(failed_without_search).
    """
    counts = Counter()
    for record in records:
        judgment = judgments.get(record["qid"])
        if judgment is None or judgment.get("success") is not False:
            continue
        counts["failed"] += 1
        rate = found.get(record["qid"])
        if rate is None:
            counts["failed_unlabeled"] += 1
        elif rate == 1:
            counts["failed_with_evidence"] += 1
        elif not record["searches"]:
            counts["failed_without_search"] += 1
        else:
            counts["failed_without_evidence"] += 1
    return dict(counts)


def summarize(records: list[dict], questions: dict[str, Question], *, aliases: dict[str, str] | None = None,
              dataset=None, lookup=None, judgments: dict[str, dict] | None = None) -> dict:
    """전체와 유형별 요약. dataset, lookup이 없으면 검색 지표는 null, judgments가 없으면 실패 원인은 null."""
    aliases = aliases or {}
    scores = first_scores = found = None
    if dataset is not None and lookup is not None:
        scores, found = match_searches(records, dataset, lookup)
        first_scores, _ = match_searches(records, dataset, lookup, first_only=True)

    def section(group: list[dict]) -> dict:
        return {
            **efficiency(group),
            "answer_rewrites": answer_rewrites(group),
            "citations": citation_quality(group, questions, aliases),
            "retrieval": retrieval_quality(group, scores, first_scores, found) if scores is not None else None,
            "failure_causes": failure_causes(group, judgments, found or {}) if judgments else None,
        }

    by_category = {}
    # 정해 둔 유형을 먼저, 새 질문셋에만 있는 유형은 처음 나온 순서로 뒤에 둔다.
    for category in dict.fromkeys([*CATEGORY_ORDER, *(record["category"] for record in records)]):
        group = [record for record in records if record["category"] == category]
        if group:
            by_category[category] = section(group)
    return {"overall": section(records), "by_category": by_category}


def _load_retrieval_inputs(settings: Settings, question_set: str, questions_path: Path):
    """질문셋의 검색 라벨과 청크 파일이 모두 있을 때만 (dataset, lookup, aliases). 없으면 (None, None, aliases 또는 {}).

    검색 라벨은 V0, V1에만 있고 질문셋 파일과 같은 폴더에 둔다.
    """
    from .retrieval.chunk_lookup import ChunkLookup
    from .retrieval.experiment import QUESTION_SETS

    structure = settings.chunk_file
    if not structure.is_file():
        return None, None, {}
    from src.chunking.embedding_input import read_chunks

    lookup = ChunkLookup(read_chunks(structure))
    if question_set not in QUESTION_SETS:
        return None, None, lookup.aliases
    _, files, load_cases = QUESTION_SETS[question_set]
    # 이름이 다른 파일은 V0, V1을 고친 사본일 수 있어 원본의 라벨과 짝짓지 않는다.
    if questions_path.name != files[0] or not all((questions_path.parent / name).is_file() for name in files):
        return None, None, lookup.aliases
    return load_cases(questions_path.parent), lookup, lookup.aliases


def _load_judgments(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {row["qid"]: row for row in rows}


def write_summary(run_dir: Path, settings: Settings) -> dict:
    """실험 폴더의 agent_records.jsonl을 읽어 agent_summary.json을 쓰고 그 내용을 돌려준다. 질문셋은 run_info.json을 따른다."""
    run_info = load_run_info(run_dir / "run_info.json")
    questions_path = run_question_path(settings.data_dir, run_info)
    records = load_records(run_dir / RECORDS_FILE)
    questions = load_questions(questions_path)
    dataset, lookup, aliases = _load_retrieval_inputs(settings, run_info.question_set, questions_path)
    summary = summarize(records, questions, aliases=aliases, dataset=dataset, lookup=lookup,
                        judgments=_load_judgments(run_dir / "judgments.jsonl"))
    summary["question_set"] = run_info.question_set
    summary["notes"] = {
        "retrieval": None if dataset is not None else "질문셋의 검색 라벨이나 청크 파일이 없어 계산하지 않음(검색 라벨은 V0, V1만 지원)",
        "failure_causes": None if summary["overall"]["failure_causes"] is not None else "judgments.jsonl이 없어 계산하지 않음. score 뒤에 --summarize로 다시 만든다",
    }
    (run_dir / SUMMARY_FILE).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def format_summary(summary: dict) -> str:
    """터미널에 보여 줄 유형별 한 줄 요약. 자세한 값은 agent_summary.json에 있다."""
    names = {"simple_fact": "단순 사실", "single_document": "문서 1개", "multi_document": "여러 문서",
             "not_in_document": "문서에 없음", "follow_up": "맥락 유지", "overall": "전체"}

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
    return "\n".join(lines)
