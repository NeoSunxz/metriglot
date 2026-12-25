"""Measure formulas: `[revenue] / [orders]`. Only measures, numbers, + - * / and parentheses."""

from __future__ import annotations

import re
from collections.abc import Callable

from sqlglot import exp

from .i18n import MetriglotError

_TOKEN = re.compile(r"\s*(?:\[([a-z][a-z0-9_]*)\]|(\d+(?:\.\d+)?)|([-+*/()]))")


def _tokens(measure: str, text: str) -> list[tuple[str, str, int]]:
    out, pos = [], 0
    while text[pos:].strip():
        m = _TOKEN.match(text, pos)
        if not m:
            raise MetriglotError("FORMULA_SYNTAX", measure=measure, position=pos + 1)
        kind = ("ref", "num", "op")[m.lastindex - 1]
        out.append((kind, m.group(m.lastindex), m.start(m.lastindex) + 1))
        pos = m.end()
    return out


def references(measure: str, text: str) -> list[str]:
    return [value for kind, value, _ in _tokens(measure, text) if kind == "ref"]


def build(measure: str, text: str, resolve: Callable[[str], exp.Expression]) -> exp.Expression:
    """Parse a formula into a SQL expression tree."""
    tokens = _tokens(measure, text)
    index = depth = 0

    def peek() -> str | None:
        return tokens[index][1] if index < len(tokens) and tokens[index][0] == "op" else None

    def fail() -> MetriglotError:
        position = tokens[index][2] if index < len(tokens) else len(text) + 1
        return MetriglotError("FORMULA_SYNTAX", measure=measure, position=position)

    def atom() -> exp.Expression:
        nonlocal depth
        depth += 1
        if index >= len(tokens) or depth > 20:
            raise fail()
        tree = operand()
        depth -= 1
        return tree

    def operand() -> exp.Expression:
        nonlocal index
        kind, value, _ = tokens[index]
        if kind == "ref":
            index += 1
            return exp.paren(resolve(value))
        if kind == "num":
            index += 1
            return exp.Literal.number(value)
        if value == "-":
            index += 1
            return exp.Neg(this=exp.paren(atom()))
        if value == "(":
            index += 1
            inner = add()
            if peek() != ")":
                raise fail()
            index += 1
            return exp.paren(inner)
        raise fail()

    def mul() -> exp.Expression:
        nonlocal index
        left = atom()
        while (op := peek()) in ("*", "/"):
            index += 1
            right = atom()
            if op == "*":
                left = exp.Mul(this=left, expression=right)
            else:
                # Avoid integer division; dividing by zero yields NULL.
                numerator = exp.cast(left, "decimal")
                divisor = exp.func("NULLIF", right, exp.Literal.number(0))
                left = exp.Div(this=numerator, expression=divisor)
        return left

    def add() -> exp.Expression:
        nonlocal index
        left = mul()
        while (op := peek()) in ("+", "-"):
            index += 1
            node = exp.Add if op == "+" else exp.Sub
            left = node(this=left, expression=mul())
        return left

    tree = add()
    if index != len(tokens):
        raise fail()
    return tree
