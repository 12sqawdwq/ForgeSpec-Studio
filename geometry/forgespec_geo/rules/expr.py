"""Safe arithmetic expressions for rule data, such as "round(stroke_mm / 2 + 0.85 * pin_diameter_mm, 1)".

Names read the source part's param values. A missing value raises Missing, so a rule whose inputs
are not known yet derives nothing; `a or b` falls back to b when a is missing. Only numbers, strings,
+ - * /, unary minus, `or`, the builtins below and registered functions are allowed.
"""

from __future__ import annotations

import ast
import math
from functools import lru_cache
from typing import Any, Callable

Values = dict[str, Any]


class Missing(KeyError):
    """An input the expression needs has no value yet."""


# Domain functions (layout lengths, flange bolt patterns) take the source values as first argument.
FUNCTIONS: dict[str, Callable[..., Any]] = {}
BUILTINS: dict[str, Callable[..., Any]] = {"round": round, "min": min, "max": max, "int": int, "float": float, "ceil": math.ceil}
_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}


def register(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        FUNCTIONS[name] = fn
        return fn
    return deco


@lru_cache(maxsize=None)
def compile_expr(text: str) -> ast.expr:
    tree = ast.parse(text, mode="eval").body
    _validate(tree, text)
    return tree


def _validate(node: ast.AST, text: str) -> None:
    allowed = (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Constant, ast.Name, ast.Call, ast.Load, ast.Or, ast.USub, *_OPS)
    for n in ast.walk(node):
        if not isinstance(n, allowed):
            raise ValueError(f"expression '{text}': {type(n).__name__} is not allowed")
        if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Name) or n.keywords):
            raise ValueError(f"expression '{text}': only plain calls of named functions are allowed")
        if isinstance(n, ast.Name) and n.id.startswith("_"):
            raise ValueError(f"expression '{text}': name '{n.id}' is not allowed")
        if isinstance(n, ast.Constant) and not isinstance(n.value, (int, float, str)):
            raise ValueError(f"expression '{text}': constant {n.value!r} is not allowed")


def names(text: str) -> set[str]:
    """Param names an expression reads (function names excluded)."""
    called = {n.func.id for n in ast.walk(compile_expr(text)) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(compile_expr(text)) if isinstance(n, ast.Name)} - called


def functions(text: str) -> set[str]:
    return {n.func.id for n in ast.walk(compile_expr(text)) if isinstance(n, ast.Call)}


def evaluate(text: str, values: Values) -> Any:
    """The expression's value, or None when an input is missing."""
    try:
        return _eval(compile_expr(text), values)
    except Missing:
        return None


def _num(x: Any) -> Any:
    return float(x) if isinstance(x, str) else x


def _eval(node: ast.expr, v: Values) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        value = v.get(node.id)
        if value in (None, ""):
            raise Missing(node.id)
        return value
    if isinstance(node, ast.BinOp):
        return _OPS[type(node.op)](_num(_eval(node.left, v)), _num(_eval(node.right, v)))
    if isinstance(node, ast.UnaryOp):
        return -_num(_eval(node.operand, v))
    if isinstance(node, ast.BoolOp):  # only `or`
        for i, part in enumerate(node.values):
            try:
                value = _eval(part, v)
            except Missing:
                if i == len(node.values) - 1:
                    raise
                continue
            if value or i == len(node.values) - 1:
                return value
    if isinstance(node, ast.Call):
        name = node.func.id
        args = [_eval(a, v) for a in node.args]
        if name in BUILTINS:
            return BUILTINS[name](*[_num(a) for a in args])
        if name in FUNCTIONS:
            return FUNCTIONS[name](v, *args)
        raise ValueError(f"unknown function '{name}'")
    raise ValueError(f"unsupported expression node {type(node).__name__}")
