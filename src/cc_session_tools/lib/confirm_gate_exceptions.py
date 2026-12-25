"""Parse the 8-digit confirmation gate's exception rules.

The gate (``hooks.confirm_8digit``) ships no built-in exceptions: which gated tools a deployment
exempts, and on what condition, is that deployment's own policy. It supplies the rules in the
``CCST_CONFIRM_8DIGIT_EXCEPTIONS`` environment variable as a JSON array, for example::

    [{"tool": "mcp__example__place_order", "marker": "example_order_active"},
     {"tool": "mcp__example__send_mail", "self_send": true}]

Each rule has a ``tool`` and at least one of ``marker`` (a plain file name in the markers
directory) and ``self_send`` (``true``), optionally narrowed by ``field_equals_env`` and
``field_prefix``. Validation is all-or-nothing: any invalid entry means no rule applies, so a
typo can never change which calls are exempt. A key that is present must hold a value of the
right type: ``null`` is invalid, never a synonym for an absent key, so it cannot silently widen a
rule.

This module is pure (string in, rules or error out) so ``ccst doctor`` and the hook share one
validator. Matching lives in the hook, which owns the markers directory and the clock.
"""
from __future__ import annotations

import dataclasses
import json
import re

ENV_VAR = "CCST_CONFIRM_8DIGIT_EXCEPTIONS"
GATED_TOOLS_ENV_VAR = "CCST_CONFIRM_8DIGIT_GATED_TOOLS"
SHELL_ACTIONS_ENV_VAR = "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS"
PROTECTED_BRANCHES_ENV_VAR = "CCST_GATE_PROTECTED_BRANCHES"
BRANCH_PUSHES_ENV_VAR = "CCST_GATE_BRANCH_PUSHES"
# The kinds of shell action the gate can ask about (hooks.shell_actions).
SHELL_KINDS = ("publish", "cloud-delete", "sharing", "gate-config", "terraform", "overwrite")
_DEFAULT_PROTECTED = "main,master"

_ALLOWED_KEYS = frozenset({"tool", "marker", "self_send", "field_equals_env", "field_prefix"})
# Same name rule as the marker-allow hook, so any marker a rule names can be refreshed silently.
_MARKER_NAME_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")


@dataclasses.dataclass(frozen=True, slots=True)
class ExceptionRule:
    tool: str
    marker: str | None = None
    self_send: bool = False
    field_equals_env: tuple[tuple[str, str], ...] = ()
    field_prefix: tuple[tuple[str, str], ...] = ()


@dataclasses.dataclass(frozen=True, slots=True)
class ParsedExceptions:
    rules: tuple[ExceptionRule, ...]
    error: str | None  # None when the value is valid (or unset)


class _InvalidRule(ValueError):
    pass


def _string_map(entry: dict[str, object], key: str) -> tuple[tuple[str, str], ...]:
    if key not in entry:
        return ()
    value = entry[key]
    if not isinstance(value, dict) or not value:
        raise _InvalidRule(f'"{key}" must be a non-empty object')
    pairs: list[tuple[str, str]] = []
    for field, target in value.items():
        if not isinstance(target, str) or not field or not target:
            raise _InvalidRule(f'"{key}" keys and values must be non-empty strings')
        pairs.append((field, target))
    return tuple(pairs)


def _parse_rule(entry: object) -> ExceptionRule:
    if not isinstance(entry, dict):
        raise _InvalidRule("is not an object")
    unknown = sorted(set(entry) - _ALLOWED_KEYS)
    if unknown:
        raise _InvalidRule(f"has unknown key(s) {', '.join(unknown)}")
    tool = entry.get("tool")
    if not isinstance(tool, str) or not tool:
        raise _InvalidRule('"tool" must be a non-empty string')
    marker = entry.get("marker")
    if "marker" in entry and (
        not isinstance(marker, str) or marker in (".", "..") or not _MARKER_NAME_RE.match(marker)
    ):
        raise _InvalidRule(
            '"marker" must be a plain file name (letters, digits, ".", "_", "-")'
        )
    self_send = entry.get("self_send")
    if "self_send" in entry and self_send is not True:
        raise _InvalidRule('"self_send" must be true when present')
    if "marker" not in entry and "self_send" not in entry:
        raise _InvalidRule('needs "marker" or "self_send"; a rule with neither exempts nothing')
    return ExceptionRule(
        tool=tool,
        marker=marker if isinstance(marker, str) else None,
        self_send=self_send is True,
        field_equals_env=_string_map(entry, "field_equals_env"),
        field_prefix=_string_map(entry, "field_prefix"),
    )


def parse_gated_tools(raw: str | None) -> list[str]:
    """Parse ``CCST_CONFIRM_8DIGIT_GATED_TOOLS``: comma-separated tool names, whitespace around
    each trimmed, empty entries dropped. Unset or empty means no tool is gated."""
    return [name.strip() for name in (raw or "").split(",") if name.strip()]


@dataclasses.dataclass(frozen=True, slots=True)
class ParsedShellKinds:
    kinds: frozenset[str]
    unknown: tuple[str, ...]


def parse_shell_kinds(raw: str | None) -> ParsedShellKinds:
    """Parse ``CCST_CONFIRM_8DIGIT_SHELL_ACTIONS``, comma-separated. A name that is not a kind
    turns every kind on, so a typing error cannot open the gate."""
    names = [name.strip() for name in (raw or "").split(",") if name.strip()]
    unknown = tuple(name for name in names if name not in SHELL_KINDS)
    return ParsedShellKinds(frozenset(SHELL_KINDS if unknown else names), unknown)


def parse_protected_branches(raw: str | None) -> frozenset[str]:
    """Parse ``CCST_GATE_PROTECTED_BRANCHES``; unset or empty means main and master."""
    return frozenset(parse_gated_tools(raw) or parse_gated_tools(_DEFAULT_PROTECTED))


def parse_branch_pushes_free(raw: str | None) -> bool:
    """Parse ``CCST_GATE_BRANCH_PUSHES``: only ``free`` lets a branch move without a code."""
    return (raw or "").strip().lower() == "free"


def parse_exceptions(raw: str | None) -> ParsedExceptions:
    """Parse the variable's value. Unset or blank means no rules and no error."""
    if raw is None or not raw.strip():
        return ParsedExceptions(rules=(), error=None)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return ParsedExceptions(rules=(), error=f"not valid JSON: {e}")
    except RecursionError:
        # Deep nesting overflows the decoder; caught here so the hook and doctor fail closed
        # instead of crashing (a crashed hook does not block the call).
        return ParsedExceptions(rules=(), error="not valid JSON: nested too deeply")
    if not isinstance(data, list):
        return ParsedExceptions(rules=(), error="must be a JSON array of rule objects")
    rules: list[ExceptionRule] = []
    for idx, entry in enumerate(data):
        try:
            rules.append(_parse_rule(entry))
        except _InvalidRule as e:
            return ParsedExceptions(rules=(), error=f"entry {idx} {e}")
    return ParsedExceptions(rules=tuple(rules), error=None)


def describe_rule(rule: ExceptionRule) -> str:
    """One-line summary of a rule, for ``ccst doctor`` and the hook's allow message."""
    conditions: list[str] = []
    if rule.marker is not None:
        conditions.append(f"marker {rule.marker}")
    if rule.self_send:
        conditions.append("self-send")
    conditions.extend(f"{field} == ${env}" for field, env in rule.field_equals_env)
    conditions.extend(f"{field} starts with {prefix!r}" for field, prefix in rule.field_prefix)
    return f"{rule.tool}: {' and '.join(conditions)}"
