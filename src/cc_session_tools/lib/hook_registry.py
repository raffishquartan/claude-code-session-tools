"""The set of hooks this build of CCST can dispatch, and what each one does.

Single source of truth for three consumers that must agree on which hook
names are live:

- ``cli.ccst`` dispatches ``ccst hooks run <name>`` through HOOK_VERBS and
  renders HOOK_DESCRIPTIONS in the install table.
- ``hooks_install.prune_stale_hooks`` removes settings.json entries naming a
  hook that is no longer here.
- ``lib.doctor.check_no_stale_hooks`` reports those entries before they wedge
  a session.

HOOK_VERBS, not config/hooks-bundle.json, is the authority on "can this build
run that hook". The bundle is the default *selection* installed by ``ccst
hooks install``; an operator may deliberately install a non-default hook with
``--hook``, and pruning against the bundle would silently undo that. The two
happen to list the same names today, which is exactly why the distinction is
worth writing down before they diverge.
"""
from __future__ import annotations

HOOK_VERBS: dict[str, str] = {
    "bash-hard-deny": "hooks.bash_hard_deny",
    "marker-allow": "hooks.marker_allow",
    "confirm-8digit": "hooks.confirm_8digit",
    "after-response": "hooks.after_response",
    "worklog-guard": "hooks.worklog_guard",
    "session-tag": "hooks.session_tag",
    "last-screenshot": "hooks.last_screenshot",
    "messaging-deliver": "hooks.messaging_deliver",
    "catchup": "hooks.catchup",
    "pending-migration": "hooks.pending_migration",
    "context-window-warning": "hooks.context_window_warning",
    "pdata-sync": "hooks.pdata_sync",
    "self-improvement-nudge": "hooks.self_improvement_nudge",
    "hooks-path-warning": "hooks.hooks_path_warning",
    "pm-due-digest": "hooks.pm_due_digest",
    "correspondence-mirror": "hooks.correspondence_mirror",
    "pm-task-redirect": "hooks.pm_task_redirect",
}


HOOK_DESCRIPTIONS: dict[str, str] = {
    "bash-hard-deny": "Hard-deny gate for Bash: blocks deletes (except inside the session's own scratchpad), delete-by-move, gh/curl mutations, sudo, opentabs self-approval, telemetry-log reads (telemetry.db/fires.jsonl); names the rule in each refusal and logs it to telemetry; then reviews what is left (tiered: allowlist, heuristics, model; CCST_REVIEW_BLOCK=1 lets a dangerous verdict block, CCST_REVIEW_UNAVAILABLE says what happens when it cannot check: ask, allow or block) and auto-allows it (PreToolUse, Bash)",
    "marker-allow": "Auto-approves a bare `touch` of a skill marker under ~/.cache/claude/markers/ (PreToolUse, Bash)",
    "confirm-8digit": "Enforces an 8-digit confirmation gate before risky tool calls",
    "after-response": "Touches a .last-active sentinel so `ccs --order-by active` can sort by recency",
    "worklog-guard": "Blocks manual /compact if the session's WORKLOG.md is stale (PreCompact, matcher: manual)",
    "session-tag": "For ccd/ccr-launched sessions: writes the session tag file so ccusage can map UUIDs to human-readable names, and emits additionalContext telling the assistant the tag/session-dir is already set",
    "last-screenshot": "Resolves the newest screenshot for the >lss token, injects its path and keeps a copy in the session's working/ folder",
    "messaging-deliver": "Delivers inter-session messages (digest + auto-read + receipts) on session start and each prompt; at the end of a turn hands over what other sessions of the same project sent (off with CCST_PROJECT_MESSAGES=announce)",
    "catchup": "Reconciles+launches missed scheduled jobs (ccsched) detached and surfaces a catch-up digest (SessionStart + UserPromptSubmit)",
    "pending-migration": "Detects legacy pre-1.0.0 flat-file data left unmigrated (ccmsg/ccsched/sessions/telemetry) and surfaces a FAIL digest pointing at `ccst migrate all`, plus pdata project databases still on format 3 (integer ids) pointing at `ccst pdata migrate-uuid` and the runbook, and records or messages that have yet to move to the form of 7.0.0 pointing at `ccst upgrade`; honours `ccst doctor --mute` (SessionStart)",
    "context-window-warning": "Nudges toward /compact when the context window passes 150k/200k tokens; silenced for the session by /context-override (Stop)",
    "pdata-sync": "Multi-laptop `ccst pdata` sync: rehydrates this project's DB from the published dump when it dominates local and the project isn't occupied by another live session (SessionStart), and publishes a fresh dump when local has new writes (SessionEnd); surfaces forks/checksum failures via Telegram + the catch-up digest",
    "self-improvement-nudge": "Shows one line, at most once a day, when a periodic configuration self-improvement review is due by age or signal count (reads `ccst self-improvement` state only; silent when the config repository's own bash nudge is installed) (SessionStart)",
    "pm-due-digest": "Shows the current project's overdue and soon-due deadlines and stale workstreams (SessionStart); silent when there are none",
    "correspondence-mirror": "Asks a starting session to mirror its project's new correspondence and report it, one session per project an hour (SessionStart); silent without a correspondence/ folder or an installed mirror skill; off with CCST_CORRESPONDENCE_MIRROR=off",
    "pm-task-redirect": "Refuses TaskCreate in a project that has adopted the record standard and gives the action-record command instead (PreToolUse, TaskCreate)",
    "hooks-path-warning": "Warns, never blocks, when git's core.hooksPath names no folder so git silently runs no hooks: at session start and before `git commit` or `git push` (SessionStart + PreToolUse, Bash)",
}

# Every settings.json hook entry CCST owns is spelled `ccst hooks run <name>`.
# Both the prune and the doctor check key off this prefix so a third-party or
# hand-written hook entry is never touched.
HOOK_COMMAND_PREFIX = "ccst hooks run "


def hook_name_from_command(command: str) -> str | None:
    """The ``<name>`` in ``ccst hooks run <name>``, or None if not ours."""
    if not command.startswith(HOOK_COMMAND_PREFIX):
        return None
    return command[len(HOOK_COMMAND_PREFIX):].strip() or None
