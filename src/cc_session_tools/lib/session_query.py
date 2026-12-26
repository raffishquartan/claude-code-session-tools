"""The expression ``ccs --where`` takes: ``(name:a OR name:b) AND NOT content:"x y" AND msgs:>10``.

``OR`` binds loosest, then ``AND`` (also implied between two terms), then ``NOT``. The three words count
only in capitals and unquoted. A term without a field searches the name.
"""
from __future__ import annotations

import operator
import re
from collections.abc import Callable
from dataclasses import dataclass

from cc_session_tools.lib.session_records import COUNT_FIELDS, SessionRecord

_SUBSTRING_FIELDS = ("name", "path", "machine", "model")
SEARCH_FIELDS = (*_SUBSTRING_FIELDS, "uuid", "content", *COUNT_FIELDS)
_MAX_DEPTH = 50

_QUOTED = r'"(?:[^"\\]|\\.)*"'
_TOKEN_RE = re.compile(
    rf'\s*(?:(?P<paren>[()])|(?P<field>[A-Za-z_]+):(?P<value>{_QUOTED}|[^\s()"]+)|(?P<text>{_QUOTED})|(?P<word>[^\s()"]+))'
)
_NUMBER_RE = re.compile(r"(>=|<=|!=|>|<|=|)(\d+(?:\.\d+)?)")
# `msgs>10`, `name=prod`, and what is left of `msgs > 10` or `msgs :>10`.
_SLIP_RE = re.compile(rf"(?:{'|'.join(SEARCH_FIELDS)})?(?:[<>=]|!=|:).*")
_COMPARE: dict[str, Callable[[float, float], bool]] = {
    ">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le,
    "=": operator.eq, "": operator.eq, "!=": operator.ne,
}
_COST = {"kb": 1, "content": 2, **{name: 3 for name in COUNT_FIELDS if name != "kb"}, "model": 3}


class QueryError(ValueError):
    """The expression cannot be read."""


@dataclass(frozen=True)
class Query:
    """A parsed expression. ``cost`` orders the parts so that cheap ones run first."""

    matches: Callable[[SessionRecord], bool]
    cost: int


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str
    field: str = ""


def _unquote(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text[1:-1]) if text.startswith('"') else text


def _tokens(expression: str) -> list[_Token]:
    found: list[_Token] = []
    position = 0
    text = expression.rstrip()
    while position < len(text):
        m = _TOKEN_RE.match(text, position)
        if m is None or not m["paren"] and re.match(r'[^\s()]', text[m.end():]):
            raise QueryError(f"a quote is not closed, or touches a word: {text[position:].strip()}")
        word = m["word"] or ""
        if m["paren"]:
            found.append(_Token(m["paren"], m["paren"]))
        elif m["field"]:
            found.append(_Token("term", _unquote(m["value"]), m["field"]))
        elif m["text"]:
            found.append(_Token("term", _unquote(m["text"]), "name"))
        elif word in ("AND", "OR", "NOT"):
            found.append(_Token(word, word))
        elif re.fullmatch(r"[A-Za-z_]+:", word):
            raise QueryError(f"{word} needs a value")
        elif _SLIP_RE.fullmatch(word):
            raise QueryError(f"cannot read {word}: write a term without spaces, like msgs:>10 or name:prod")
        else:
            found.append(_Token("term", word, "name"))
        position = m.end()
    return found


def lower_case_operators(expression: str) -> list[str]:
    """The words of *expression* that were perhaps meant as operators."""
    return [m["word"] for m in _TOKEN_RE.finditer(expression) if m["word"] in ("and", "or", "not")]


def _term(field: str, value: str) -> Query:
    if field not in SEARCH_FIELDS:
        raise QueryError(f"no field {field!r} (fields: {', '.join(SEARCH_FIELDS)}); quote text that holds a colon")
    if not value:
        raise QueryError(f"{field}: needs a value")
    cost = _COST.get(field, 0)
    if field in COUNT_FIELDS:
        m = _NUMBER_RE.fullmatch(value)
        if m is None:
            raise QueryError(f"{field}:{value} needs a number, with >, >=, <, <=, = or != before it if wanted")
        compare, limit = _COMPARE[m[1]], float(m[2])

        def compares(record: SessionRecord) -> bool:
            known = record.get(field)
            return isinstance(known, (int, float)) and compare(known, limit)

        return Query(compares, cost)
    if field == "content":
        return Query(lambda record: record.contains(value), cost)
    if field == "uuid":
        return Query(lambda record: any(uuid.startswith(value) for uuid in record.uuids), cost)
    if field == "machine":
        return Query(lambda record: any(value in m for m in record.machines), cost)
    if field == "model":
        return Query(lambda record: any(value in m for m in _models(record)), cost)
    return Query(lambda record: value in str(record.get(field) or ""), cost)


def _models(record: SessionRecord) -> list[str]:
    models = record.get("models")
    return models if isinstance(models, list) else []


def _all_of(parts: list[Query]) -> Query:
    ordered = sorted(parts, key=lambda q: q.cost)
    return Query(lambda record: all(q.matches(record) for q in ordered), ordered[-1].cost)


def _any_of(parts: list[Query]) -> Query:
    ordered = sorted(parts, key=lambda q: q.cost)
    return Query(lambda record: any(q.matches(record) for q in ordered), ordered[-1].cost)


class _Parser:
    def __init__(self, tokens: list[_Token]) -> None:
        self._tokens = tokens
        self._next = 0

    def _peek(self) -> str:
        return self._tokens[self._next].kind if self._next < len(self._tokens) else "end"

    def _take(self, kind: str) -> bool:
        if self._peek() != kind:
            return False
        self._next += 1
        return True

    def parse(self) -> Query:
        query = self._or(0)
        if self._peek() != "end":
            raise QueryError("a ) has no matching (")
        return query

    def _or(self, depth: int) -> Query:
        parts = [self._and(depth)]
        while self._take("OR"):
            parts.append(self._and(depth))
        return _any_of(parts)

    def _and(self, depth: int) -> Query:
        parts = [self._not(depth)]
        while self._take("AND") or self._peek() in ("term", "NOT", "("):
            parts.append(self._not(depth))
        return _all_of(parts)

    def _not(self, depth: int) -> Query:
        if depth > _MAX_DEPTH:
            raise QueryError(f"more than {_MAX_DEPTH} levels of ( and NOT")
        if self._take("NOT"):
            inner = self._not(depth + 1)
            return Query(lambda record: not inner.matches(record), inner.cost)
        if self._take("("):
            inner = self._or(depth + 1)
            if not self._take(")"):
                raise QueryError("a ( is not closed")
            return inner
        if self._peek() != "term":
            raise QueryError(f"a search term is missing before {'the end' if self._peek() == 'end' else self._peek()}")
        token = self._tokens[self._next]
        self._next += 1
        return _term(token.field, token.value)


def parse(expression: str) -> Query:
    tokens = _tokens(expression)
    if not tokens:
        raise QueryError("the expression is empty")
    return _Parser(tokens).parse()
