"""V1 질문의 인용문으로 검색 평가용 초안을 만든다."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .dataset import Question, evaluation_mode, load_v1

QUESTIONS = "v1_questions_50.json"
LABELS = "v1_retrieval_labels.json"
CHECKSUM = "v1_questions_50.sha256"


def make_label(row):
    q = Question.model_validate(row)
    mode = evaluation_mode(q, row.get("expected_behavior"))
    citations = [] if mode in {"no_answer", "no_retrieval"} else q.evidence
    groups = [
        dict(group_id=f"G{i + 1}", description=f"{c.doc_id} 인용 {i + 1}",
             evidence_indices=[i], match_type="all")
        for i, c in enumerate(citations)
    ]
    # 두 인용 모두 같은 전광판 크기를 독립적으로 명시한다.
    if q.qid == "V1-F-08":
        if len(citations) != 2 or not all("242inch" in c.quote for c in citations):
            raise ValueError("V1-F-08의 대체 인용 두 건을 다시 확인하세요.")
        groups = [dict(group_id="G1", description="LED 전광판 크기",
                       evidence_indices=[0, 1], match_type="any")]
    return dict(qid=q.qid, retrieval=dict(
        evaluation_mode=mode,
        relevant_doc_ids=list(dict.fromkeys(c.doc_id for c in citations)),
        evidence_groups=groups, filters={}, filter_source=None,
        standalone_question=None, retrieval_tags=[],
    ))


def generate(directory: Path):
    raw = (directory / QUESTIONS).read_bytes()
    labels = [make_label(row) for row in json.loads(raw)]
    outputs = {
        LABELS: json.dumps(labels, ensure_ascii=False, indent=2) + "\n",
        CHECKSUM: hashlib.sha256(raw).hexdigest() + "\n",
    }
    for name in outputs:
        if (directory / name).exists():
            raise FileExistsError(f"기존 파일을 보호하기 위해 중단했습니다. {directory / name}")
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        (stage / QUESTIONS).write_bytes(raw)
        for name, text in outputs.items():
            (stage / name).write_text(text, encoding="utf-8")
        dataset = load_v1(stage)
        if dataset.exclusions["incomplete"]:
            raise ValueError("필수 인용이 없는 문항이 있습니다.")
    for name, text in outputs.items():
        with (directory / name).open("x", encoding="utf-8") as out:
            out.write(text)
    return dataset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("data/evaluation/v1"))
    args = parser.parse_args()
    try:
        dataset = generate(args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{args.directory} 검색 라벨 초안 {len(dataset.cases)}건, 기본 평가 {len(dataset.baseline)}건")


if __name__ == "__main__":
    main()
