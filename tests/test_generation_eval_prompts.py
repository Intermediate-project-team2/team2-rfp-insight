"""채점 모델 프롬프트(judge-v2) 빈칸 채우기 테스트. 자료는 모두 지어낸 값이다."""

from evaluation.generation.prompts import JUDGE_PROMPT, JUDGE_PROMPT_VERSION, build_judge_prompt
from evaluation.generation.schema import Context
from generation_eval_helpers import make_answer, make_question


def test_prompt_version_is_judge_v2():
    # 프롬프트를 바꾸면 버전도 바꿔야 이전 채점 결과와 섞이지 않는다
    assert JUDGE_PROMPT_VERSION == "judge-v2"


def test_prompt_explains_agent_behaviors_and_asks_for_asked_user():
    # 에이전트 질문셋의 abstain, ask_user를 설명하고 되물었는지를 따로 받는다
    q = make_question(expected_behavior="ask_user", key_facts=("어느 공고인지 물음",))
    p = build_judge_prompt(q, make_answer(answer="수협 공고가 2건입니다. 어느 공고를 말씀하시나요?"))
    assert "[기대 행동]\nask_user\n" in p
    assert "no_answer, abstain: 자료에 정보가 없다고 답함" in p and "ask_user: 답하기 전에 사용자에게 되물음" in p
    assert '"asked_user": false' in p
    # 공고의 값과 고객사의 값을 비교한 결론은 지어낸 말로 세지 않는다
    assert "비교하거나 계산해서 낸 결론" in p


def test_prompt_numbers_key_facts():
    p = build_judge_prompt(make_question(key_facts=("가", "나")), make_answer())
    assert "[꼭 들어갈 내용]\n1. 가\n2. 나\n" in p


def test_prompt_lists_must_not_with_dashes():
    p = build_judge_prompt(make_question(must_not=("12개월", "24개월")), make_answer())
    assert "[이러면 실패]\n- 12개월\n- 24개월\n" in p


def test_prompt_empty_values_become_none_word():
    p = build_judge_prompt(make_question(scoring_note="", history=()), make_answer())
    assert "[앞 대화]\n없음\n" in p and "[채점 참고]\n없음\n" in p


def test_prompt_empty_lists_become_none_word():
    p = build_judge_prompt(make_question(must_not=(), key_facts=()), make_answer(contexts=()))
    assert "[이러면 실패]\n없음\n" in p
    assert "[꼭 들어갈 내용]\n없음\n" in p
    assert "[모델에게 준 자료]\n없음\n" in p


def test_prompt_formats_history_roles():
    q = make_question(history=({"role": "user", "content": "A기관 기간은?"},
                               {"role": "assistant", "content": "8개월입니다."}))
    assert "사용자: A기관 기간은?\n시스템: 8개월입니다." in build_judge_prompt(q, make_answer())


def test_prompt_formats_contexts_with_and_without_chunk_id():
    a = make_answer(contexts=(Context("D001#0001", "D001", "본문1"), Context(None, "D002", "메타")))
    p = build_judge_prompt(make_question(), a)
    assert "[자료 1] (문서 D001, 조각 D001#0001)\n본문1\n\n[자료 2] (문서 D002)\n메타" in p


def test_prompt_puts_question_behavior_and_answer():
    q = make_question(question="예산은?", expected_behavior="no_answer")
    p = build_judge_prompt(q, make_answer(answer="문서에 없습니다."))
    assert "[질문]\n예산은?\n" in p
    assert "[기대 행동]\nno_answer\n" in p
    assert "[채점할 답변]\n문서에 없습니다." in p


def test_prompt_keeps_json_example_braces():
    p = build_judge_prompt(make_question(), make_answer())
    assert p.rstrip().endswith('"context_kept": null}')
    assert "{history}" not in p and "{answer}" not in p


def test_prompt_value_with_placeholder_text_is_not_replaced_again():
    # 답변 글 안에 "{contexts}" 같은 글자가 있어도 다시 바뀌지 않아야 한다
    p = build_judge_prompt(make_question(), make_answer(answer="{contexts} 그대로"))
    assert "[채점할 답변]\n{contexts} 그대로" in p


def test_prompt_empty_answer_marked():
    assert "[채점할 답변]\n(빈 답변)" in build_judge_prompt(make_question(), make_answer(answer=""))


def test_template_has_matched_key_facts_instruction():
    # 채점 모델은 점수 대신 key_facts 번호를 돌려준다(설계 5-4)
    assert "matched_key_facts" in JUDGE_PROMPT
    assert "[정답에 필요한 개수]" not in JUDGE_PROMPT
