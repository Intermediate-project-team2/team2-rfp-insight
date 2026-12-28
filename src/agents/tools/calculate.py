"""계산 도구. LLM이 암산하지 않고 정확한 값을 얻는다."""

import ast
import operator
from datetime import date

from langchain_core.tools import tool

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}


def safe_eval(expression: str) -> int | float:
    """숫자, + - * /, 괄호만 계산한다. eval을 쓰지 않으므로 다른 코드는 실행되지 않는다."""

    def evaluate(node: ast.AST) -> int | float:
        # True, False도 int라서 따로 거절한다.
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](evaluate(node.operand))
        raise ValueError("숫자와 + - * / 괄호만 쓸 수 있습니다.")

    return evaluate(ast.parse(expression, mode="eval").body)


@tool(parse_docstring=True)
def calculate(expression: str) -> str:
    """사칙연산 수식을 계산한다. 금액의 합계, 차이, 평균처럼 정확한 계산이 필요할 때 쓴다.

    날짜 사이의 일수는 이 도구가 아니라 days_between으로 계산한다.

    Args:
        expression: 계산할 수식. 숫자와 + - * / 괄호만 쓴다. 단위와 쉼표는 빼고 숫자만 넣는다. 예: "480000000 - 350000000"
    """
    try:
        return str(safe_eval(expression))
    except Exception as error:
        # 고칠 방향을 알려 주어 LLM이 다시 시도하게 한다.
        return f"계산 오류: {error} 숫자와 사칙연산만 넣어 다시 시도하세요."


@tool(parse_docstring=True)
def days_between(start_date: str, end_date: str) -> str:
    """start_date부터 end_date까지 며칠인지 계산한다. 마감까지 남은 일수, 두 날짜의 간격에 쓴다.

    end_date가 더 이르면 음수가 나온다.

    Args:
        start_date: 시작 날짜. YYYY-MM-DD 형식으로 넣는다. 예: "2026-12-19"
        end_date: 끝 날짜. YYYY-MM-DD 형식으로 넣는다. 예: "2027-01-05"
    """
    try:
        days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days
    except ValueError:
        return "계산 오류: 날짜는 YYYY-MM-DD 형식으로 넣어 다시 시도하세요. 예: 2027-01-05"
    return f"{days}일"
