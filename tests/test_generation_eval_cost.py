"""채점 모델 설정 파일 읽기와 비용 계산 테스트. API를 부르지 않는다.

tiktoken은 처음 쓸 때 인코딩 파일을 인터넷에서 내려받아 저장해 둔다(보내는 데이터는 없음).
"""

import json
import math

import pytest

from evaluation.generation.cost import (
    Budget,
    call_cost_usd,
    count_tokens,
    estimate_input_tokens,
    price_warning,
    response_format_tokens,
)
from evaluation.generation.schema import EvalInputError, Verdict
from evaluation.generation.settings import DEFAULT_CONFIG_PATH, Price, load_judge_config
from generation_eval_helpers import make_config


def _write_config(tmp_path, **changes):
    """저장소 설정 파일을 복사해 일부만 바꾼 임시 설정 파일을 만든다."""
    raw = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    raw.update(changes)
    path = tmp_path / "judge.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path, raw


# --- 설정 파일 ---

def test_repo_config_loads():
    # 저장소 파일이 형식에 맞는지만 본다. 단가 값은 확인하지 않는다
    c = load_judge_config()
    assert c.judge_model == "gpt-6.1-terra" and c.judge_price is not None


def test_missing_config_field_is_error(tmp_path):
    path, raw = _write_config(tmp_path)
    del raw["max_output_tokens"]
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(EvalInputError, match="max_output_tokens"):
        load_judge_config(path)


def test_null_price_becomes_none(tmp_path):
    path, _ = _write_config(tmp_path, prices_per_1m_tokens={
        "gpt-6.1-terra": {"input": 1.0, "output": 5.0},
        "gpt-6-luna": {"input": None, "output": 2.0},  # 하나라도 null이면 단가 모름
    })
    c = load_judge_config(path)
    assert c.prices["gpt-6.1-terra"] == Price(1.0, 5.0)
    assert c.prices["gpt-6-luna"] is None


def test_missing_config_file_is_error(tmp_path):
    with pytest.raises(EvalInputError, match="nothing.json"):
        load_judge_config(tmp_path / "nothing.json")


# --- 단가 ---

def test_unknown_model_has_no_price():
    assert make_config().price_for("gpt-6-luna") is None
    assert make_config().price_for("local-model") is None
    assert make_config().price_for(None) is None


def test_judge_price_uses_judge_model():
    assert make_config().judge_price == Price(1.0, 5.0)


def test_price_warning_when_unchecked():
    assert "단가 미확인" in price_warning(make_config())
    assert price_warning(make_config(prices_checked_at="2026-12-19")) == ""


# --- 토큰과 비용 ---

def test_call_cost():
    # 입력 100만 토큰 × $1 + 출력 20만 토큰 × $5 = $1 + $1
    assert call_cost_usd(Price(1.0, 5.0), 1_000_000, 200_000) == pytest.approx(2.0)


def test_count_tokens_counts_korean():
    assert count_tokens("") == 0
    assert count_tokens("안녕하세요") > 0


def test_estimate_adds_margin():
    # 프롬프트의 10%(메시지 포장 몫) + 응답 형식(JSON 스키마) 몫
    text = "안녕하세요 " * 100
    assert estimate_input_tokens(text) == math.ceil(count_tokens(text) * 1.1) + response_format_tokens()


def test_response_format_share_covers_schema():
    # OpenAI가 strict 형식으로 바꾸면 스키마가 더 길어지므로, 스키마 토큰보다 넉넉해야 한다
    schema_tokens = count_tokens(json.dumps(Verdict.model_json_schema(), ensure_ascii=False))
    assert response_format_tokens() > schema_tokens


def test_estimate_of_empty_prompt_still_counts_response_format():
    # 프롬프트가 짧아도 응답 형식 몫은 늘 보내진다
    assert estimate_input_tokens("") == response_format_tokens() > 0


# --- 상한 ---

def test_budget_stops_before_exceeding():
    b = Budget(1.0)
    b.add(0.95)
    assert b.can_afford(0.05) and not b.can_afford(0.06)


def test_budget_starts_at_zero_and_adds_up():
    b = Budget(1.0)
    assert b.spent_usd == 0
    b.add(0.25)
    b.add(0.5)
    assert b.spent_usd == pytest.approx(0.75)


def test_non_utf8_config_is_error(tmp_path):
    path = tmp_path / "judge.json"
    path.write_bytes('{"prices_source": "비공식"}'.encode("cp949"))
    with pytest.raises(EvalInputError, match="UTF-8"):
        load_judge_config(path)
