"""생성 평가 테스트에서 같이 쓰는 도우미.

여기 있는 문항, 답변, 근거는 모두 지어낸 값이다. RFP 원문을 넣지 않는다.
"""

from pathlib import Path

from evaluation.generation.judge import JudgeResult
from evaluation.generation.schema import Answer, Context, Question, Verdict
from evaluation.generation.settings import JudgeConfig, Price

# 이 파일은 tests/ 안에 있으므로 한 단계 위가 저장소 폴더다
REPO_ROOT = Path(__file__).resolve().parents[1]
# 실제 V1 질문셋. GitHub에 공개된 파일이라 테스트에서 읽어도 된다
V1_PATH = REPO_ROOT / "data" / "evaluation" / "v1" / "v1_questions_50.json"


def make_question(**overrides) -> Question:
    """지어낸 문항 하나. 바꾸고 싶은 필드만 넘긴다.

    예: make_question(key_facts=("a", "b"), min_key_facts=1)
    """
    # 질문셋 JSON과 같은 모양의 dict를 만들고 Question.from_dict로 바꾼다
    # (그래서 from_dict도 함께 검사된다)
    raw = {
        "qid": "T-F-01",
        "version": "V1",
        "status": "draft",
        "category": "simple_fact",
        "history": [],
        "question": "사업 기간은?",
        "answerable": "yes",
        "expected_behavior": "answer",
        "reference_answer": "계약일로부터 8개월입니다.",
        "key_facts": ["사업 기간 8개월"],
        "must_not": ["12개월이라고 답함"],
        "min_key_facts": None,
        "required_key_facts": [],
        "scoring_note": "",
        "review_note": "",
        "evidence": [],
        "absence_check": None,
    }
    # 넘겨받은 tuple은 JSON처럼 list로 바꿔서 덮어쓴다
    raw.update({k: list(v) if isinstance(v, tuple) else v for k, v in overrides.items()})
    return Question.from_dict(raw)


def make_answer(**overrides) -> Answer:
    """지어낸 답변 하나."""
    values = {
        "qid": "T-F-01",
        "answer": "사업 기간은 8개월입니다.",
        "contexts": (Context("D001#0001", "D001", "사업기간: 계약일로부터 8개월"),),
        "model": "gpt-6-luna",
        "latency_sec": 1.0,
        "input_tokens": 100,
        "output_tokens": 20,
        "error": None,
    }
    values.update(overrides)
    return Answer(**values)


def make_verdict(**overrides) -> Verdict:
    """정답이고 충실하며 거절하지 않은 채점 모델 응답."""
    values = {
        "reason": "필요한 내용을 모두 말했습니다.",
        "refused": False,
        "asked_user": False,
        "must_not_hit": False,
        "matched_key_facts": [1],
        "faithful": True,
        "unsupported_claims": [],
        "context_kept": None,
    }
    values.update(overrides)
    return Verdict(**values)


def make_config(**overrides) -> JudgeConfig:
    """테스트용 채점 모델 설정.

    저장소의 configs/generation_judge.json 대신 이 값을 쓴다.
    설정 파일의 단가나 날짜를 나중에 고쳐도 테스트가 깨지지 않게 하려는 것이다.
    """
    values = {
        "judge_model": "gpt-6.1-terra",
        "reasoning_effort": "low",
        "temperature": None,
        "max_output_tokens": 1000,
        "max_input_tokens": 100000,
        "default_budget_usd": 1.0,
        "v1_pass_margin": 1,
        "prices": {"gpt-6.1-terra": Price(1.0, 5.0), "gpt-6-luna": None},
        "prices_checked_at": None,
        "prices_source": "테스트",
    }
    values.update(overrides)
    return JudgeConfig(**values)


class FakeJudge:
    """진짜 채점 모델 대신 쓰는 가짜. 미리 정한 응답을 차례대로 돌려준다(API를 부르지 않는다).

    예: FakeJudge([JudgeResult(make_verdict(), None, 100, 20), JudgeCallError("서버 오류")])
    → 첫 호출은 정상 응답, 두 번째 호출은 오류를 던진다.
    """

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.prompts: list[str] = []  # 받은 프롬프트 기록. 테스트에서 몇 번 불렸는지 확인할 때 쓴다

    def judge(self, prompt: str) -> JudgeResult:
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response
