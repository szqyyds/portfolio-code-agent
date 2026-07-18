"""Pure, deterministic handlers used by the default registry."""

import ast
import math
import operator
from typing import Callable, Dict


Handler = Callable[[Dict[str, object]], Dict[str, object]]


_MAX_EXPRESSION_LENGTH = 256
_MAX_AST_NODES = 64
_MAX_AST_DEPTH = 16
_MAX_ABS_CONSTANT = 10**12
_MAX_ABS_EXPONENT = 12
_MAX_ABS_RESULT = 10**100


_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPERATORS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_WEATHER = {
    "beijing": {"city": "Beijing", "condition": "sunny", "temperature_c": 22},
    "shanghai": {"city": "Shanghai", "condition": "cloudy", "temperature_c": 24},
    "shenzhen": {"city": "Shenzhen", "condition": "rain", "temperature_c": 28},
}
_CITY_ALIASES = {
    "北京": "beijing",
    "上海": "shanghai",
    "深圳": "shenzhen",
}
_KNOWLEDGE = {
    "nuc-router": "NUC-Router is a deterministic tool-routing lab.",
    "python": "Python is a high-level general-purpose programming language.",
    "tool registry": "A tool registry maps named tool profiles to handlers.",
}
_ORDERS = {
    "ORD-1001": {"order_id": "ORD-1001", "status": "processing", "total": 125.5},
    "ORD-1002": {"order_id": "ORD-1002", "status": "shipped", "total": 89.0},
    "ORD-1003": {"order_id": "ORD-1003", "status": "delivered", "total": 42.75},
}
_EXCHANGE_RATES = {
    "USD/CNY": 7.2,
    "EUR/USD": 1.08,
    "GBP/USD": 1.27,
}
_DOCUMENTS = {
    "router-overview": "The router selects an action from the stable action vocabulary.",
    "tool-safety": "The calculator accepts only numeric arithmetic AST nodes.",
    "evaluation-guide": "Evaluation records decisions and deterministic tool results.",
}


def calculator(arguments: Dict[str, object]) -> Dict[str, object]:
    expression = arguments.get("expression")
    if not isinstance(expression, str):
        raise ValueError("expression must be a string")
    if len(expression) > _MAX_EXPRESSION_LENGTH:
        raise ValueError("expression is too long")
    try:
        tree = ast.parse(expression, mode="eval")
        _validate_ast_limits(tree)
        value = _evaluate_expression(tree.body)
        _validate_result(value)
    except (
        ArithmeticError,
        RecursionError,
        SyntaxError,
        TypeError,
        ValueError,
    ) as error:
        raise ValueError("expression must contain safe arithmetic only") from error
    return {"value": value}


def _validate_ast_limits(tree: ast.AST) -> None:
    stack = [(tree, 1)]
    node_count = 0
    while stack:
        node, depth = stack.pop()
        node_count += 1
        if node_count > _MAX_AST_NODES or depth > _MAX_AST_DEPTH:
            raise ValueError("expression is too complex")
        stack.extend(
            (child, depth + 1) for child in ast.iter_child_nodes(node)
        )


def _evaluate_expression(node: ast.AST) -> object:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        if isinstance(node.value, bool) or abs(node.value) > _MAX_ABS_CONSTANT:
            raise ValueError("numeric constant is out of bounds")
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
        result = _UNARY_OPERATORS[type(node.op)](
            _evaluate_expression(node.operand)
        )
        _validate_result(result)
        return result
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
        if isinstance(node.op, ast.Pow):
            exponent = _evaluate_expression(node.right)
            if (
                isinstance(exponent, bool)
                or not isinstance(exponent, int)
                or abs(exponent) > _MAX_ABS_EXPONENT
            ):
                raise ValueError("exponent is out of bounds")
            result = operator.pow(_evaluate_expression(node.left), exponent)
            _validate_result(result)
            return result
        result = _BINARY_OPERATORS[type(node.op)](
            _evaluate_expression(node.left), _evaluate_expression(node.right)
        )
        _validate_result(result)
        return result
    raise ValueError("unsupported expression")


def _validate_result(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("result must be numeric")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("result must be finite")
    if abs(value) > _MAX_ABS_RESULT:
        raise ValueError("result is out of bounds")


def weather_lookup(arguments: Dict[str, object]) -> Dict[str, object]:
    raw_city = _required_text(arguments, "city")
    city = _CITY_ALIASES.get(raw_city, raw_city.lower())
    if city not in _WEATHER:
        raise ValueError("city not found")
    return dict(_WEATHER[city])


def knowledge_search(arguments: Dict[str, object]) -> Dict[str, object]:
    query = _required_text(arguments, "query").lower()
    matches = [
        {"topic": topic, "fact": fact}
        for topic, fact in _KNOWLEDGE.items()
        if query in topic or query in fact.lower()
    ]
    return {"results": matches}


def order_lookup(arguments: Dict[str, object]) -> Dict[str, object]:
    order_id = _required_text(arguments, "order_id").upper()
    if order_id not in _ORDERS:
        raise ValueError("order not found")
    return dict(_ORDERS[order_id])


def exchange_rate(arguments: Dict[str, object]) -> Dict[str, object]:
    pair = _required_text(arguments, "pair").upper()
    if pair not in _EXCHANGE_RATES:
        raise ValueError("exchange pair not found")
    return {"pair": pair, "rate": _EXCHANGE_RATES[pair]}


def document_search(arguments: Dict[str, object]) -> Dict[str, object]:
    query = _required_text(arguments, "query").lower()
    matches = [
        {"document_id": document_id, "text": text}
        for document_id, text in _DOCUMENTS.items()
        if query in document_id or query in text.lower()
    ]
    return {"results": matches}


def _required_text(arguments: Dict[str, object], name: str) -> str:
    value = arguments.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{0} must be a non-empty string".format(name))
    return value.strip()
