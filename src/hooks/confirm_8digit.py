"""8-digit confirmation guard hook.

Reads a CC PreToolUse JSON payload from stdin and decides whether to allow,
warn, or block the tool call. The decision rests on three transcript-based
checks (configured exceptions short-circuit them):

  1. The latest user turn in the parent transcript is *exactly* 8 digits.
  2. The assistant turn immediately preceding that user turn offered the
     same 8-digit code via "Respond with ... <code>".
  3. No gated tool has already fired *after* that user turn (replay defence).

If all three hold and the assistant-to-user reply gap is under 30 minutes,
the call is allowed. Otherwise the hook either prints a warning (default,
``CCST_ENFORCE_8DIGIT=warn``) or blocks with exit 2 (``=block``) - and, either
way, pushes the same message as a Telegram notification via
``lib.scheduler.notify.send_telegram`` (best-effort; never changes the exit
code or stderr message on its own failure), so the block/warn reaches the
user even when they are away from the terminal.

Exceptions come only from the ``CCST_CONFIRM_8DIGIT_EXCEPTIONS`` env var (a JSON
array of rules, see :mod:`cc_session_tools.lib.confirm_gate_exceptions`); CCST
ships none built in. A rule can require a fresh skill marker under
``~/.cache/claude/markers/`` (override with ``CCST_MARKERS_DIR``; 1-hour TTL by
file mtime), a self-send, input fields equal to env vars, or field prefixes. An
invalid value applies no exceptions and says so on stderr (fail closed). A marker
shows only that something touched the file in the last hour - the ``marker-allow``
hook lets the agent itself do that without a prompt - so it is never user consent.

The gated-tool list itself comes from ``CCST_CONFIRM_8DIGIT_GATED_TOOLS`` (a
comma-separated list of tool names) - never hardcoded, because this module
ships in a public repo and which tools a deployment considers sensitive
enough to gate is that deployment's own configuration, not CCST's. When the
variable is unset, no tool is gated.

Fail-safe: when the transcript cannot be located the hook ALWAYS exits 2
with a clear message, regardless of CCST_ENFORCE_8DIGIT, because we cannot
verify confirmation without it. With ``CCST_ENFORCE_8DIGIT=block``, any
unexpected error also exits 2: Claude Code treats every other non-zero exit
as non-blocking, so a crash would otherwise let the gated call through.
"""
from __future__ import annotations

import dataclasses
import datetime
import json
import os
import sys
import time
from collections.abc import Sequence
from typing import Literal

from cc_session_tools.lib.confirm_gate_exceptions import ENV_VAR as EXCEPTIONS_ENV_VAR
from cc_session_tools.lib.confirm_gate_exceptions import (
    GATED_TOOLS_ENV_VAR,
    ExceptionRule,
    describe_rule,
    parse_exceptions,
    parse_gated_tools,
)
from cc_session_tools.lib.scheduler.notify import send_telegram
from hooks.markers import markers_dir
from hooks.transcript import (
    TranscriptNotFound,
    Turn,
    find_intervening_gated_call,
    find_preceding_assistant_offer,
    find_recent_8digit,
    load_transcript,
)

_MARKER_TTL_S = 60 * 60  # 1 hour
_GAP_LIMIT_S = 30 * 60  # 30 minutes between offer and reply


def _gated_tools_from_env() -> list[str]:
    """Return the gated-tool allowlist from CCST_CONFIRM_8DIGIT_GATED_TOOLS.

    Comma-separated tool names, whitespace around each trimmed, empty entries
    dropped. Unset or empty means no tool is gated - CCST ships no default,
    since the concrete list is a deployment's own personal-policy
    configuration, not something this public package hardcodes.
    """
    return parse_gated_tools(os.environ.get(GATED_TOOLS_ENV_VAR))


@dataclasses.dataclass(frozen=True, slots=True)
class VerificationResult:
    exit_code: Literal[0, 2]
    message: str  # printed to stderr; empty on clean allow


# ---------- configured exceptions ----------


def _marker_fresh(name: str) -> bool:
    p = markers_dir() / name
    try:
        age = time.time() - p.stat().st_mtime
    except OSError:
        return False
    return age <= _MARKER_TTL_S


# Every input key a self-send may carry. self_send understands Gmail-shaped mail tools only; a key
# outside this set might name another recipient (reply_to, recipients, ...), so it refuses.
_SELF_SEND_KEYS = frozenset(
    {
        "to", "cc", "bcc", "from_email", "from_name", "user_google_email",
        "subject", "body", "body_format", "thread_id", "in_reply_to", "references", "attachments", "include_signature",
    }
)


def _is_self_send(tool_input: dict[str, object]) -> bool:
    """True if the message goes solely to the user's own address, from that address, with no
    cc/bcc - it cannot reach anyone else. The self address is ``NOTIFY_EMAIL``; unset means
    never. The sender is an explicit Send-As alias (``from_email``) if given, else the
    authenticated account (``user_google_email``). Any input key outside ``_SELF_SEND_KEYS``,
    or a ``to``/sender/``cc``/``bcc`` value that is not a plain string, means no."""
    self_email = os.environ.get("NOTIFY_EMAIL", "").strip().lower()
    if not self_email or not set(tool_input) <= _SELF_SEND_KEYS:
        return False
    to = tool_input.get("to")
    sender = tool_input.get("from_email") or tool_input.get("user_google_email")
    if not isinstance(to, str) or not isinstance(sender, str):
        return False
    for copy_field in ("cc", "bcc"):
        copied = tool_input.get(copy_field)
        if copied is not None and (not isinstance(copied, str) or copied.strip()):
            return False
    return to.strip().lower() == self_email and sender.strip().lower() == self_email


def _rule_matches(rule: ExceptionRule, tool_name: str, tool_input: dict[str, object]) -> bool:
    if rule.tool != tool_name:
        return False
    if rule.marker is not None and not _marker_fresh(rule.marker):
        return False
    if rule.self_send and not _is_self_send(tool_input):
        return False
    for field, env_name in rule.field_equals_env:
        expected = os.environ.get(env_name, "")
        if not expected or str(tool_input.get(field, "")) != expected:
            return False
    for field, prefix in rule.field_prefix:
        if not str(tool_input.get(field, "")).startswith(prefix):
            return False
    return True


def _check_exceptions(
    tool_name: str,
    tool_input: dict[str, object],
    exceptions: Sequence[ExceptionRule],
) -> str | None:
    """Return a reason string for the first configured rule that matches, else None."""
    for rule in exceptions:
        if _rule_matches(rule, tool_name, tool_input):
            return f"configured exception ({describe_rule(rule)})"
    return None


# ---------- gap check ----------


def _parse_iso(ts: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _gap_ok(turns: list[Turn], user_idx: int) -> bool:
    """True iff the most recent assistant turn before user_idx is within
    ``_GAP_LIMIT_S`` of the user turn. Missing/unparseable timestamps fail
    closed (return False)."""
    user_ts = _parse_iso(turns[user_idx].timestamp)
    if user_ts is None:
        return False
    for idx in range(user_idx - 1, -1, -1):
        if turns[idx].role == "assistant":
            asst_ts = _parse_iso(turns[idx].timestamp)
            if asst_ts is None:
                return False
            return (user_ts - asst_ts).total_seconds() <= _GAP_LIMIT_S
        if turns[idx].role == "user":
            return False
    return False


# ---------- main verify logic ----------


def verify(
    hook_input: dict[str, object],
    gated_tools: list[str],
    exceptions: Sequence[ExceptionRule] = (),
) -> VerificationResult:
    tool_name = str(hook_input.get("tool_name", ""))
    tool_input_raw = hook_input.get("tool_input")
    tool_input = tool_input_raw if isinstance(tool_input_raw, dict) else {}
    session_id = str(hook_input.get("session_id", ""))
    # Prefer CLAUDE_PROJECT_DIR (always the project root) over hook_input["cwd"],
    # which for Bash tool calls reflects the bash working directory and changes
    # with `cd` — it is NOT reliable for locating the session transcript.
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or str(hook_input.get("cwd", ""))
    enforce = os.environ.get("CCST_ENFORCE_8DIGIT", "warn").strip().lower()

    # 0. Only gated tools are subject to confirmation. Any other tool is
    #    allowed unconditionally - this makes a no-matcher catch-all hook
    #    registration safe (it would otherwise block every tool call).
    if tool_name not in gated_tools:
        return VerificationResult(exit_code=0, message="")

    # 1. Configured exceptions short-circuit before any transcript lookup.
    exception_reason = _check_exceptions(tool_name, tool_input, exceptions)
    if exception_reason is not None:
        return VerificationResult(
            exit_code=0,
            message=f"[8digit-allow] {tool_name}: {exception_reason}",
        )

    # 2. Locate transcript. Missing transcript ALWAYS blocks - we cannot
    #    verify the confirmation without it.
    try:
        turns = load_transcript(session_id=session_id, cwd=cwd)
    except TranscriptNotFound as e:
        message = (
            f"[8digit-block] cannot verify 8-digit confirmation for "
            f"{tool_name}: transcript not found ({e}). Re-run from a real "
            f"Claude Code session, or set the appropriate skill marker."
        )
        send_telegram(message)
        return VerificationResult(exit_code=2, message=message)

    # 3. Three-part verification.
    failures: list[str] = []
    found = find_recent_8digit(turns)
    if found is None:
        failures.append("latest user turn is not exactly 8 digits")
        verified = False
        user_idx = -1
        code = ""
    else:
        code, user_idx = found
        if not find_preceding_assistant_offer(turns, user_idx, code):
            failures.append(
                f"no preceding assistant 'Respond with {code}' offer"
            )
        if find_intervening_gated_call(turns, user_idx, gated_tools):
            failures.append(
                "a gated tool has already fired after this user turn (replay)"
            )
        if not _gap_ok(turns, user_idx):
            failures.append(
                "assistant-to-user reply gap exceeds 30 minutes "
                "(or timestamps unparseable)"
            )
        verified = not failures

    if verified:
        return VerificationResult(
            exit_code=0,
            message=f"[8digit-allow] {tool_name}: code {code} verified",
        )

    detail = "; ".join(failures) if failures else "verification failed"
    if enforce == "block":
        message = (
            f"[8digit-block] {tool_name}: {detail}. Generate a fresh "
            f"8-digit code, share it as 'Respond with NNNNNNNN ...', and "
            f"only proceed if the user replies with exactly that string."
        )
        send_telegram(message)
        return VerificationResult(exit_code=2, message=message)
    message = (
        f"[8digit-warn] {tool_name}: {detail}. "
        f"(Set CCST_ENFORCE_8DIGIT=block to enforce.)"
    )
    send_telegram(message)
    return VerificationResult(exit_code=0, message=message)


def main(argv: list[str] | None = None) -> int:
    try:
        return _run()
    except Exception as e:
        if os.environ.get("CCST_ENFORCE_8DIGIT", "warn").strip().lower() != "block":
            raise
        print(
            f"[8digit-block] unexpected error in the confirmation gate "
            f"({type(e).__name__}: {e}); blocking the call (fail closed)",
            file=sys.stderr,
        )
        return 2


def _run() -> int:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        print(f"[8digit-warn] malformed hook input JSON: {e}", file=sys.stderr)
        return 0
    if not isinstance(data, dict):
        print("[8digit-warn] hook input is not a JSON object", file=sys.stderr)
        return 0
    gated_tools = _gated_tools_from_env()
    parsed = parse_exceptions(os.environ.get(EXCEPTIONS_ENV_VAR))
    if parsed.error is not None and str(data.get("tool_name", "")) in gated_tools:
        print(
            f"[8digit-warn] {EXCEPTIONS_ENV_VAR} is invalid ({parsed.error}); "
            f"no exceptions applied",
            file=sys.stderr,
        )
    result = verify(data, gated_tools=gated_tools, exceptions=parsed.rules)
    if result.message:
        print(result.message, file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
