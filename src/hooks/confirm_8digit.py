"""8-digit confirmation guard hook.

Reads a CC PreToolUse JSON payload from stdin and decides whether a gated call runs. A call is gated when its
tool is listed, or when it is a shell command or file write whose action is of a configured kind
(``CCST_CONFIRM_8DIGIT_SHELL_ACTIONS``, :mod:`hooks.shell_actions`). Configured exceptions
short-circuit listed tools only; otherwise all of these must hold:

  1. The human's latest message is *exactly* 8 digits, typed less than 30 minutes ago.
  2. Exactly one assistant message asked for that code, asked for no other, and was sent within
     30 minutes before the reply. A code offered once proves which message the user read.
  3. That message holds this call's approval line (:mod:`hooks.approval`) in a code block.
  4. That code has not already run this exact call (:mod:`hooks.gate_ledger`).

Otherwise the call is blocked with exit 2 and the message says what to show the user. Only
``CCST_ENFORCE_8DIGIT=warn`` lets it through with a warning. Either way a short Telegram
notification is sent (best-effort, tool name only).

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

Fail-safe: a missing transcript always exits 2, and while enforcing so do unreadable input and
any unexpected error: Claude Code treats every other non-zero exit as non-blocking, so a crash
would otherwise let the call through. A hook that times out or cannot start is covered by
``onFailure: block`` on the registration.
"""
from __future__ import annotations

import collections
import dataclasses
import datetime
import functools
import hashlib
import json
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from cc_session_tools.lib.confirm_gate_exceptions import ENV_VAR as EXCEPTIONS_ENV_VAR
from cc_session_tools.lib.confirm_gate_exceptions import (
    GATED_TOOLS_ENV_VAR,
    BRANCH_PUSHES_ENV_VAR,
    PROTECTED_BRANCHES_ENV_VAR,
    SHELL_ACTIONS_ENV_VAR,
    ExceptionRule,
    describe_rule,
    parse_exceptions,
    parse_gated_tools,
    parse_branch_pushes_free,
    parse_protected_branches,
    parse_shell_kinds,
)
from cc_session_tools.lib.scheduler.notify import post_json, send_telegram
from hooks import gate_ledger
from hooks.approval import action_id, approval_line, offer_holds
from hooks import overwrite
from hooks.git_repo import repository_of
from hooks.markers import markers_dir
from hooks.transcript import (
    TranscriptNotFound,
    Turn,
    find_offers,
    find_recent_8digit,
    load_transcript,
    offered_codes,
)

_MARKER_TTL_S = 60 * 60  # 1 hour
_GAP_LIMIT_S = 30 * 60  # 30 minutes between offer and reply, and between reply and call
_FLUSH_WAIT_S = 1.0  # the transcript can lag behind the conversation
_FLUSH_POLL_S = 0.1
_TELEGRAM_TIMEOUT_S = 3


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


# ---------- approval check ----------


def _enforcing() -> bool:
    return os.environ.get("CCST_ENFORCE_8DIGIT", "block").strip().lower() != "warn"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_iso(ts: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _within_gap(earlier: datetime.datetime, later: datetime.datetime) -> bool:
    return (later - earlier).total_seconds() <= _GAP_LIMIT_S


def _find_approval(turns: list[Turn], line: str) -> tuple[str | None, list[str]]:
    """The code that approves *line*, or the reasons there is none."""
    found = find_recent_8digit(turns)
    if found is None:
        return None, ["the user's latest message is not exactly 8 digits"]
    code, user_idx = found
    offers = find_offers(turns[:user_idx], code)
    if not offers:
        return None, [f"no preceding assistant 'Respond with {code}' offer"]
    if len(offers) > 1:
        return None, [f"code {code} was offered in more than one message"]
    offer = offers[0].content
    # Anything the user said or refused after the offer withdraws it.
    since = turns[turns.index(offers[0]) + 1 : user_idx]
    if any(turn.role != "assistant" for turn in since):
        return None, ["the user replied or refused something after the offer"]
    if sum(code in turn.content for turn in turns[:user_idx] if turn.role == "assistant") > 1:
        return None, [f"code {code} appears in more than one message"]
    failures: list[str] = []
    if offered_codes(offer) != {code}:
        failures.append("the offer asks for more than one code")
    if not offer_holds(offer, line, code):
        failures.append(
            "the offer does not hold this call's approval line in a code block, or has something "
            "outside it that is not allowed (<, ]:, an indented fence, another eight-digit number)"
        )
    user_ts = _parse_iso(turns[user_idx].timestamp)
    offer_ts = _parse_iso(offers[0].timestamp)
    if user_ts is None or offer_ts is None or not _within_gap(offer_ts, user_ts):
        failures.append("assistant-to-user reply gap exceeds 30 minutes (or timestamps unparseable)")
    elif not _within_gap(user_ts, _now()):
        failures.append("the code was typed more than 30 minutes ago")
    return (None, failures) if failures else (code, [])


# ---------- main verify logic ----------


def _notify(tool_name: str, outcome: str) -> None:
    # `ccst gate verify` runs the gate with no code on purpose and must send nothing.
    if os.environ.get("CCST_NO_NOTIFY"):
        return
    # Tool name only: the input may hold message text or addresses.
    send_telegram(
        f"[8digit-{outcome}] {tool_name}: confirmation needed",
        post=functools.partial(post_json, timeout=_TELEGRAM_TIMEOUT_S),
    )


_SHELL_TOOLS = frozenset({"Bash", "Monitor"})
_FILE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


@dataclasses.dataclass(frozen=True, slots=True)
class _ShellRequest:
    """What to approve for a shell command or file write, and the folders it may push from."""

    name: str
    tool_input: dict[str, object]
    push_folders: tuple[str, ...] = ()
    # Shorten nothing on the approval line: the file's new text is the action.
    show_all: bool = False
    # Why no code unlocks the call; empty when one does.
    refusal: str = ""
    # Saved Terraform plans the call applies.
    tf_digests: tuple[str, ...] = ()
    # Files the call writes, to record as the session's own once it is allowed.
    writes: tuple[tuple[str, str], ...] = ()


_TF_WAY = (
    "No code unlocks this. Make a plan (terraform plan -out=x.tfplan), run `ccst tf review x.tfplan`, "
    "then run the `ccst tf apply` line it prints as a command of its own."
)


# How many files an approval line names before giving a number.
_MAX_NAMED = 20


def _owned(writes: dict[str, set[str]], path: str) -> bool:
    """True if the session created *path*, or last left it holding what it holds now."""
    held = writes.get(path)
    return held is not None and ("" in held or overwrite.file_digest(path) in held)


def _version(path: str) -> str:
    try:
        status = os.stat(path)
    except OSError:
        return "gone"
    return f"{path}:{status.st_size}:{status.st_mtime_ns}"


def _replaces(files: Sequence[tuple[str, str]]) -> dict[str, object]:
    """The fields that say which files lose content, and bind the code to what they hold now."""
    names = [f"{path} ({why})" for path, why in files[:_MAX_NAMED]]
    if len(files) > _MAX_NAMED:
        folders = collections.Counter(os.path.dirname(path) for path, _ in files[_MAX_NAMED:])
        rest = ", ".join(f"{count} in {folder}" for folder, count in folders.most_common())
        names.append(f"and {len(files) - _MAX_NAMED} more: {rest}")
    held = "".join(_version(path) for path, _ in files)
    return {"REPLACES": ", ".join(names), "content_now": hashlib.sha256(held.encode()).hexdigest()[:12]}


def _edited(tool_name: str, tool_input: dict[str, object], before: str) -> str:
    """The content an ``Edit`` or ``MultiEdit`` call leaves."""
    edits = tool_input.get("edits") if tool_name == "MultiEdit" else [tool_input]
    for edit in edits if isinstance(edits, list) else []:
        count = -1 if edit.get("replace_all") else 1
        before = before.replace(str(edit.get("old_string", "")), str(edit.get("new_string", "")), count)
    return before


def _file_request(
    tool_name: str, tool_input: dict[str, object], folder: str, kinds: frozenset[str], session_id: str
) -> _ShellRequest | None:
    from hooks import shell_actions

    raw = str(tool_input.get(_FILE_TOOLS[tool_name], ""))
    labels: list[str] = []
    files: list[tuple[str, str]] = []
    writes: list[tuple[str, str]] = []
    if shell_actions.GATE_CONFIG in kinds and shell_actions.is_gate_config(raw, folder):
        labels.append(shell_actions.GATE_CONFIG)
    path = overwrite.real(folder or None, raw)
    # A notebook call edits one cell, so only the other tools can replace or take over a file.
    if shell_actions.OVERWRITE in kinds and path is not None and tool_name != "NotebookEdit":
        if not os.path.exists(path):
            writes.append((path, ""))
        else:
            current = Path(path).read_bytes()
            text = current.decode(errors="surrogateescape")
            after = (
                str(tool_input.get("content", "")) if tool_name == "Write"
                else _edited(tool_name, tool_input, text)
            )
            left = after.encode(errors="surrogateescape")
            lost = overwrite.losses([path], shell_actions.fresh_git())
            if left != current:
                if not lost or _owned(gate_ledger.writes_of(session_id), path):
                    writes.append((path, hashlib.sha256(left).hexdigest()))
                elif tool_name == "Write":
                    labels.append(shell_actions.OVERWRITE)
                    files.extend(lost)
                    writes.append((path, hashlib.sha256(left).hexdigest()))
    if not labels:
        return _ShellRequest("", {}, writes=tuple(writes)) if writes else None
    request = {**tool_input, **(_replaces(files) if files else {})}
    return _ShellRequest(
        f"{tool_name}:{'+'.join(labels)}", request,
        show_all=shell_actions.GATE_CONFIG in labels, writes=tuple(writes),
    )


def _shell_request(
    tool_name: str, tool_input: dict[str, object], folder: str, kinds: frozenset[str], session_id: str
) -> _ShellRequest | None:
    """What a shell command or file write needs: a request with a name needs a code; one with an
    empty name only records writes; None needs nothing."""
    # Imported here: the scanner is large, and most installations gate no shell action.
    from hooks import shell_actions

    if tool_name in _FILE_TOOLS:
        try:
            return _file_request(tool_name, tool_input, folder, kinds, session_id)
        except Exception as e:  # noqa: BLE001 - a code can still approve it
            return _ShellRequest(f"{tool_name}:unclassified", {
                **tool_input, "does": f"something the gate could not work out ({type(e).__name__})",
            })
    command = str(tool_input.get("command", ""))
    protected = parse_protected_branches(os.environ.get(PROTECTED_BRANCHES_ENV_VAR))
    noted: list[tuple[str, str]] | None = [] if shell_actions.OVERWRITE in kinds else None
    try:
        detected = shell_actions.detect_command(
            command, folder, protected, noted,
            free_pushes=parse_branch_pushes_free(os.environ.get(BRANCH_PUSHES_ENV_VAR)),
        )
    except Exception as e:  # noqa: BLE001 - a code can still approve it, so a bug cannot lock the shell
        if shell_actions.TERRAFORM in kinds and shell_actions.mentions_terraform_apply(command):
            return _ShellRequest(f"{tool_name}:terraform", {"command": command}, refusal=_TF_WAY)
        return _ShellRequest(f"{tool_name}:unclassified", {
            "command": command,
            "does": f"something the gate could not work out ({type(e).__name__})",
            "folder": folder,
        }, (folder,))
    writes = tuple(noted or [])
    owned: dict[str, set[str]] | None = None
    actions = []
    for action in (a for a in detected if a.kind in kinds):
        if action.kind == shell_actions.OVERWRITE:
            owned = gate_ledger.writes_of(session_id) if owned is None else owned
            lost = tuple((p, why) for p, why in action.files if not _owned(owned, p))
            if not lost:
                continue
            action = dataclasses.replace(action, files=lost)
        actions.append(action)
    if not actions:
        return _ShellRequest("", {}, writes=writes) if writes else None
    if refused := [a.summary for a in actions if a.refused]:
        return _ShellRequest(
            f"{tool_name}:terraform", {"command": command},
            refusal=f"{'; '.join(dict.fromkeys(refused))}. {_TF_WAY}",
        )
    label = "+".join(sorted({a.kind for a in actions}))
    request: dict[str, object] = {
        "command": command,
        "does": "; ".join(dict.fromkeys(a.summary for a in actions)),
        "folder": folder,
    }
    if files := list(dict.fromkeys(f for a in actions for f in a.files)):
        request |= _replaces(files)
    # A code for a script is for the script as it was read.
    scripts = dict.fromkeys(script for a in actions for script in a.scripts)
    if scripts:
        request["script"] = "; ".join(scripts)
    publishes = [a.folder or folder for a in actions if a.kind == shell_actions.PUBLISH]
    return _ShellRequest(
        f"{tool_name}:{label}", request, tuple(dict.fromkeys(publishes)),
        tf_digests=tuple(a.tf_digest for a in actions if a.tf_digest), writes=writes,
    )


def verify(
    hook_input: dict[str, object],
    gated_tools: list[str],
    exceptions: Sequence[ExceptionRule] = (),
    shell_kinds: frozenset[str] = frozenset(),
) -> VerificationResult:
    tool_name = str(hook_input.get("tool_name", ""))

    # 0. Only listed tools, and shell or file tools while some kind of shell action is on, are
    #    subject to confirmation. Any other call is allowed unconditionally - this makes a
    #    no-matcher catch-all hook registration safe (it would otherwise block every tool call).
    listed = tool_name in gated_tools
    shell = bool(shell_kinds) and (tool_name in _SHELL_TOOLS or tool_name in _FILE_TOOLS)
    if not listed and not shell:
        return VerificationResult(exit_code=0, message="")

    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        return _refuse(tool_name, "the tool input is not an object")
    session_id = str(hook_input.get("session_id", ""))
    # Prefer CLAUDE_PROJECT_DIR (always the project root) over hook_input["cwd"],
    # which for Bash tool calls reflects the bash working directory and changes
    # with `cd` — it is NOT reliable for locating the session transcript.
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or str(hook_input.get("cwd", ""))

    # A shell action comes first, so that no exception for a listed tool covers it. The folder
    # the command runs in matters here, not the project's.
    request = None
    if shell:
        request = _shell_request(
            tool_name, tool_input, str(hook_input.get("cwd", "")), shell_kinds, session_id
        )
    writes: tuple[tuple[str, str], ...] = ()
    if request is not None and not request.name:
        # Nothing here needs a code; remember what the session writes, unless the tool is listed.
        writes, request = request.writes, None
        if not listed:
            gate_ledger.record_writes(session_id, writes)
    push_folders: tuple[str, ...] = ()
    tf_digests: tuple[str, ...] = ()
    show_all = False
    if request is not None and request.refusal:
        return _refuse(request.name, request.refusal)
    if request is not None:
        tool_name, tool_input = request.name, request.tool_input
        push_folders, show_all = request.push_folders, request.show_all
        tf_digests = request.tf_digests
        writes = request.writes
    elif not listed:
        return VerificationResult(exit_code=0, message="")
    else:
        # 1. Configured exceptions short-circuit before any transcript lookup.
        exception_reason = _check_exceptions(tool_name, tool_input, exceptions)
        if exception_reason is not None:
            gate_ledger.record_writes(session_id, writes)
            return VerificationResult(
                exit_code=0,
                message=f"[8digit-allow] {tool_name}: {exception_reason}",
            )

    # 2. Read the approval from the transcript. A missing transcript ALWAYS
    #    blocks - we cannot verify the confirmation without it.
    line = approval_line(tool_name, tool_input, show_all=show_all)
    deadline = time.monotonic() + _FLUSH_WAIT_S
    try:
        code, failures = _find_approval(load_transcript(session_id=session_id, cwd=cwd), line)
        while code is None and time.monotonic() < deadline:
            time.sleep(_FLUSH_POLL_S)
            code, failures = _find_approval(load_transcript(session_id=session_id, cwd=cwd), line)
    except TranscriptNotFound as e:
        _notify(tool_name, "block")
        return VerificationResult(
            exit_code=2,
            message=f"[8digit-block] cannot verify 8-digit confirmation for "
            f"{tool_name}: transcript not found ({e}). Re-run from a real "
            f"Claude Code session, or set the appropriate skill marker.",
        )

    # 3. Spend the approval.
    if code is not None:
        if gate_ledger.record_use(
            code, action_id(tool_name, tool_input), session_id, line, _now().isoformat()
        ):
            _record_publishes(push_folders, session_id)
            gate_ledger.record_writes(session_id, writes)
            for digest in tf_digests:
                gate_ledger.record_tf_approval(session_id, digest, _now().isoformat())
            return VerificationResult(exit_code=0, message=f"[8digit-allow] {tool_name}: code {code} verified")
        failures = [f"code {code} has already run this exact call"]

    return _refuse(
        tool_name,
        "; ".join(failures) + ". To ask for approval, send one message holding this line, "
        "unchanged, in a code block, then 'Respond with NNNNNNNN' with a new code from the "
        f"generate-8digit-code skill. Proceed only if the user replies with those digits.\n{line}",
    )


def _record_publishes(folders: tuple[str, ...], session_id: str) -> None:
    """Tell the git pre-push hook which repositories this approval pushes from."""
    for folder in folders:
        repo = repository_of(folder)
        if repo is not None:
            gate_ledger.record_publish(session_id, repo, _now().isoformat())


def _refuse(tool_name: str, detail: str) -> VerificationResult:
    if _enforcing():
        _notify(tool_name, "block")
        return VerificationResult(exit_code=2, message=f"[8digit-block] {tool_name}: {detail}")
    _notify(tool_name, "warn")
    return VerificationResult(
        exit_code=0,
        message=f"[8digit-warn] {tool_name}: {detail}\n(CCST_ENFORCE_8DIGIT=warn: not enforced.)",
    )


def main(argv: list[str] | None = None) -> int:
    try:
        return _run()
    except Exception as e:
        if not _enforcing():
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
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[8digit-block] malformed hook input JSON: {e}", file=sys.stderr)
        return 2 if _enforcing() else 0
    if not isinstance(data, dict):
        print("[8digit-block] hook input is not a JSON object", file=sys.stderr)
        return 2 if _enforcing() else 0
    gated_tools = _gated_tools_from_env()
    parsed = parse_exceptions(os.environ.get(EXCEPTIONS_ENV_VAR))
    shell = parse_shell_kinds(os.environ.get(SHELL_ACTIONS_ENV_VAR))
    if shell.unknown:
        print(
            f"[8digit-warn] {SHELL_ACTIONS_ENV_VAR} has unknown kind(s) {', '.join(shell.unknown)}; "
            f"every kind is on",
            file=sys.stderr,
        )
    if parsed.error is not None and str(data.get("tool_name", "")) in gated_tools:
        print(
            f"[8digit-warn] {EXCEPTIONS_ENV_VAR} is invalid ({parsed.error}); "
            f"no exceptions applied",
            file=sys.stderr,
        )
    result = verify(data, gated_tools=gated_tools, exceptions=parsed.rules, shell_kinds=shell.kinds)
    if result.message:
        print(result.message, file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
