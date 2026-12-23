"""Pin the blocked or allowed outcome of every command the bash-hard-deny tests use.

``tests/data/bash_hard_deny_outcomes.json`` lists each command string that the hook test
modules passed to ``check_command`` when the file was generated, with the outcome the hook
gave it then. This test replays every string and fails if any outcome changes, so a change
meant only to alter messages or logging cannot alter what is blocked without notice.

Limits of this method - read these before trusting a green run:

- Outcomes are pinned under one fixed context only (``_pinned_context``): no session
  scratchpad, no ``/tmp`` allowance, cwd ``/home/alice/project-alpha``, ``HOME=/home/alice``,
  an empty working directory, ``CCST_FIRES_ACCESS`` unset and the merged-branch check
  stubbed to refuse (no network). The original tests run most strings under other contexts
  (a real scratchpad, ``/tmp`` allowed), and only they check those outcomes. A change that
  alters scratchpad or ``/tmp`` behaviour can pass here.
- Strings that named a temporary path were dropped when the file was generated: their
  outcome depends on files the original test created, and such paths can contain the local
  username. Those cases are covered only by the original tests.
- The corpus is a snapshot. A test added later is not in it until someone regenerates the
  file, and a string that was never in any test is not pinned at all. It proves that known
  cases did not move; it says nothing about commands nobody wrote down.
- It pins blocked versus allowed, not which rule blocked or the message text.

Regenerate only when a behaviour change is intended and reviewed: harvest the strings the
hook tests pass to ``check_command``, then record ``_outcome`` for each inside
``_pinned_context`` and review the diff of this file line by line.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, check_command, check_command_detailed

DATA = Path(__file__).parent / "data" / "bash_hard_deny_outcomes.json"
_CTX = HookContext(cwd="/home/alice/project-alpha")


@contextmanager
def _pinned_context(workdir: Path) -> Iterator[None]:
    """The fixed environment every pinned outcome was recorded under."""
    env = {k: v for k, v in os.environ.items() if k != "CCST_FIRES_ACCESS"}
    env["HOME"] = "/home/alice"
    old_cwd = Path.cwd()
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
        bash_hard_deny, "refusal_reason", lambda _delete, _cwd: "stubbed: no network in tests"
    ):
        os.chdir(workdir)
        try:
            yield
        finally:
            os.chdir(old_cwd)


def _outcome(command: str) -> bool:
    """True when the hook blocks *command* under the pinned context."""
    return check_command(command, _CTX) is not None


def _cases() -> list[dict[str, object]]:
    cases: list[dict[str, object]] = json.loads(DATA.read_text(encoding="utf-8"))
    return cases


def test_corpus_is_not_empty() -> None:
    cases = _cases()
    assert len(cases) > 300
    assert any(c["blocked"] for c in cases) and any(not c["blocked"] for c in cases)


def test_every_pinned_outcome_is_unchanged(tmp_path: Path) -> None:
    changed: list[str] = []
    with _pinned_context(tmp_path):
        for case in _cases():
            command = case["command"]
            assert isinstance(command, str)
            if _outcome(command) != case["blocked"]:
                changed.append(f"{'now allowed' if case['blocked'] else 'now blocked'}: {command!r}")
    assert not changed, "outcomes changed:\n" + "\n".join(changed)


_FIXED_TRIGGERS = frozenset({
    "dynamic-command-word", "dynamic-shell-string", "dynamic-here-string", "shell-reads-stdin",
    "dynamic-eval", "dynamic-inline-script", "arithmetic", "function-definition",
    "data-heredoc-next-to-code", "nesting-too-deep", "unparseable", "xargs-targets",
    "rmdir-parents", "find-files0-from", "find-follows-symlinks", "no-literal-targets",
    "target-outside-allowed", "no-session-scratchpad", "opaque-command",
    "link-or-move-in-command", "delete", "delete-by-move", "move-call", "gh-delete",
    "curl-delete", "interpreter-reads-stdin", "script-written-in-line", "script-changed-in-line",
    "xargs-supplies-code", "dynamic-python-code", "git-config-include", "line-built-code",
    "stdin-code", "xargs-code", "unreadable-script-write", "glob-qualifier-code",
    "expansion-runs-code", "command-table",
})
_DECODERS = frozenset({
    "base64", "base32", "basenc", "b64decode", "b32decode", "b16decode", "a85decode", "b85decode",
    "decodebytes", "atob", "xxd", "uudecode", "openssl", "unhexlify", "fromhex", "fromcharcode",
    "rot13", "gunzip", "zcat", "bunzip2", "unxz", "unzstd", "gzip", "bzip2", "xz", "zstd",
    "decompress", "buffer-from",
})
_OPACITY = _FIXED_TRIGGERS - {
    "xargs-targets", "rmdir-parents", "find-files0-from", "find-follows-symlinks",
    "no-literal-targets", "target-outside-allowed", "no-session-scratchpad",
    "opaque-command", "link-or-move-in-command", "delete", "delete-by-move", "move-call",
    "gh-delete", "curl-delete", "line-built-code", "stdin-code", "xargs-code",
    "unreadable-script-write", "glob-qualifier-code", "expansion-runs-code", "command-table",
}


def _is_fixed_trigger(trigger: str) -> bool:
    if trigger in _FIXED_TRIGGERS:
        return True
    kind, _, name = trigger.partition(":")
    if kind == "opaque-runner":
        return name in bash_hard_deny._OPAQUE_RUNNERS or name == "crontab"
    if kind == "mention":
        return name in bash_hard_deny._MENTION_IDS or name in (
            "other", "sudo", "doas", "admin-privileges",
        )
    if kind == "privilege":
        return name in bash_hard_deny._PRIVILEGE_COMMANDS or name == "dynamic"
    if kind == "decoder":
        return name in _DECODERS
    if kind == "delete-option":
        return name in (
            "tar", "rsync", "git-clean", "rclone", "diskutil", "zip", "7z", "trash-empty",
        )
    return False


def test_every_pinned_refusal_names_a_listed_rule_and_fixed_triggers(tmp_path: Path) -> None:
    """Over the whole corpus: a rule from the list, triggers only from fixed vocabularies,
    and an opaque-command refusal always says what made the command opaque."""
    with _pinned_context(tmp_path):
        for case in _cases():
            command = case["command"]
            assert isinstance(command, str)
            denial = check_command_detailed(command, _CTX)
            if denial is None:
                continue
            assert denial.rule in bash_hard_deny.RULES, command
            assert all(_is_fixed_trigger(t) for t in denial.trigger), (command, denial.trigger)
            assert len(denial.detail) <= 200
            if denial.rule == "delete-opaque":
                assert any(
                    t in _OPACITY or t.startswith("opaque-runner:") for t in denial.trigger
                ), command
                assert denial.trigger[-1].startswith("mention:"), command


@pytest.mark.parametrize("command", ["ls -la", "rm -rf /home/alice/project-alpha"])
def test_pinned_context_is_deterministic(tmp_path: Path, command: str) -> None:
    with _pinned_context(tmp_path):
        assert _outcome(command) == _outcome(command)
