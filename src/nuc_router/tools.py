"""Pure, deterministic handlers used by the default registry."""

import ast
import operator
from typing import Callable, Dict


Handler = Callable[[Dict[str, object]], Dict[str, object]]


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
    try:
        node = ast.parse(expression, mode="eval").body
        value = _evaluate_expression(node)
    except (ArithmeticError, SyntaxError, TypeError, ValueError) as error:
        raise ValueError("expression must contain safe arithmetic only") from error
    return {"value": value}


def _evaluate_expression(node: ast.AST) -> object:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        if isinstance(node.value, bool):
            raise ValueError("booleans are not numeric constants")
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
        return _UNARY_OPERATORS[type(node.op)](_evaluate_expression(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
        return _BINARY_OPERATORS[type(node.op)](
            _evaluate_expression(node.left), _evaluate_expression(node.right)
        )
    raise ValueError("unsupported expression")


def weather_lookup(arguments: Dict[str, object]) -> Dict[str, object]:
    city = _required_text(arguments, "city").lower()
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
