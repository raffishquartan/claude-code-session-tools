"""Sets variables in the ``env`` block of a settings file and leaves every other character of it as it is.

The file can hold other people's keys and tokens, so it is not written anew from what was read, and nothing of it is ever shown.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping

_SPACE = re.compile(r"[ \t\r\n]*")
_STEP = "  "


class Unusable(ValueError):
    """Why the text cannot be changed, as the end of a sentence about the file."""


def _skip(text: str, at: int) -> int:
    found = _SPACE.match(text, at)
    return found.end() if found else at


def _members(text: str, begin: int) -> tuple[dict[str, tuple[int, int]], int]:
    """Where each value of the object that begins at *begin* is, and where the last one ends. *text* is valid JSON."""
    decoder = json.JSONDecoder()
    found: dict[str, tuple[int, int]] = {}
    end = begin + 1
    at = _skip(text, end)
    while text[at] != "}":
        if text[at] == ",":
            at = _skip(text, at + 1)
        key, at = decoder.raw_decode(text, at)
        start = _skip(text, _skip(text, at) + 1)
        _, end = decoder.raw_decode(text, start)
        if key in found:
            raise Unusable(f"names {key} twice")
        found[key] = (start, end)
        at = _skip(text, end)
    return found, end


def _indent(text: str, at: int) -> str:
    """The white space at the start of the line that *at* is in."""
    line = text[text.rfind("\n", 0, at) + 1:at]
    return line[:len(line) - len(line.lstrip())]


def _put(text: str, begin: int, key: str, value: str) -> str:
    """Set *key* of the object at *begin* to the JSON *value*."""
    found, end = _members(text, begin)
    if key in found:
        start, stop = found[key]
        return f"{text[:start]}{value}{text[stop:]}"
    member = f"{json.dumps(key)}: {value}"
    if found:
        return f"{text[:end]},{text[begin + 1:_skip(text, begin + 1)]}{member}{text[end:]}"
    outer = _indent(text, begin)
    return f"{text[:begin]}{{\n{outer}{_STEP}{member}\n{outer}{text[_skip(text, begin + 1):]}"


def read(text: str) -> dict[str, object]:
    """The ``env`` block. Raises Unusable."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise Unusable("is not JSON") from exc
    env = data.get("env", {}) if isinstance(data, dict) else None
    if not isinstance(env, dict):
        raise Unusable("does not hold settings with an env block")
    return env


def changed(text: str, values: Mapping[str, str]) -> str:
    """*text* with *values* set. Raises Unusable."""
    wanted = {**read(text), **values}
    begin = _skip(text, 0)
    if "env" not in _members(text, begin)[0]:
        text = _put(text, begin, "env", "{}")
    for name, value in values.items():
        text = _put(text, _members(text, begin)[0]["env"][0], name, json.dumps(value))
    if read(text) != wanted:
        raise Unusable("has a form that this command cannot change safely")
    return text
