"""ccst — Claude Code Session Tools umbrella CLI.

Entry point: ccst <noun> <verb> [options]

Current subcommands:
  hooks install [--hook <name>]  Merge hook entries from the bundled set (or a
                                 custom --source) into a target settings.json.
  hooks uninstall [--hook <name>] Remove hook entries from a target settings.json.
  hooks allowlist list|add|remove|verify
                                 Manage the bash-security-review reviewed-script allowlist.
  hooks run <name>               Run a Claude Code hook by name.
                                 Available hooks: bash-hard-deny,
                                 marker-allow,
                                 confirm-8digit, after-response, worklog-guard,
                                 session-tag.
  skills install                 Symlink bundled skills into ~/.claude/skills/.
  skills uninstall [--skill <name>] Remove bundled skill symlinks.
  doctor                         Health-check: PATH, env vars, settings.json,
                                 hook registrations, skill symlinks, PyPI drift.
  shell install                  Write the ccl() wrapper function to a fragment
                                 file in ~/.shellrc.d/ (or --fragments-dir).
  shell uninstall                Remove that ccl() fragment file.
  sessions migrate               One-shot migration of the flat tag cache,
                                 activity sentinels, and cc-doctor-mutes.json
                                 into sessions.db. Non-destructive; never
                                 deletes old files automatically.
  sessions list                  List all sessions recorded in sessions.db
                                 (debug/inspection; --json for scripting).
  names check                    Read-only: what stands in the way of names with their kind
                                 (project:NAME, repo:NAME) in stores, messages, mutes, jobs and
                                 instruction files. Exit 0 when nothing does, 1 otherwise.
  names migrate | rollback       Move the records and messages of 6.x to the form of 7.0.0, or back.
                                 Dry run unless --write.
  upgrade                        Everything after an upgrade from 6.x, in the safe order, and what is left
                                 to do. Asks before it changes your files. Safe to run again.
  names rewrite [FILE...]        Put project: or repo: before bare names in the commands of your
                                 instruction files. Dry run unless --write; --undo TIME restores.
  telemetry trim                 Trim telemetry.db by size / age (see ccst telemetry trim --help).
  telemetry query                Query recent hook fires from telemetry.db (see
                                 ccst telemetry query --help).
  telemetry recover <hash>...    Recover the Bash command behind each bash-security-review
                                 or bash-hard-deny input_hash from the firing sessions'
                                 transcripts, one compact line per hash (requires
                                 CCST_FIRES_ACCESS=1; see
                                 ccst telemetry recover --help).
  gc report                      Report orphaned per-session-uuid entries across the
                                 scheduler, messaging, and session-env stores (never
                                 deletes anything).
  gc prune                       Delete the orphaned entries `gc report` finds, gated
                                 by --execute (default: dry run) and a --min-age-hours
                                 floor (default 24) so a brand-new session's own state
                                 is never mid-race deleted.
  pdata add                      Insert a new record into a project's SQLite data store (see
                                 ccst pdata --help for the full records/schema subcommand set).
  pdata search                   Find records by text, regex, --where and date range across one
                                 or more groups of a project (read-only; see
                                 ccst pdata search --help).
  pdata reconcile-session-output Backfill the session-output index from cc-sessions/*/out/ on
                                 disk for one project (--project project:NAME) or every discovered
                                 project (--all-projects). Provisioned as a 7-day ccsched job by
                                 `ccst ccsched-jobs install` — see ccst ccsched-jobs --help.
                                 --schema-only bootstraps the schema/index for --project without
                                 scanning or registering files.
  pdata verify                   Run the integrity-check backstop (row-count parity, file_path
                                 resolution, suspicious double-updates) for --project project:NAME or
                                 --all-projects and persist the result for ccst doctor.
  pdata dump                     Publish the current local DB state to
                                 .pdata-db-dump/v4/latest.sql for --project project:NAME or
                                 --all-projects. Refuses (unless --force) to overwrite an
                                 unresolved cross-machine fork.
  pdata rehydrate                Fast-forward the local DB from the published dump for
                                 --project project:NAME or --all-projects, if it's ahead. --force
                                 fast-forwards even over a diverged local revision.
  pdata resolve                  Diagnose (default, prints the diff) or apply per-record
                                 --choice UUID=local|dump resolutions for a cross-machine fork.
  pdata sync-check               Do whichever of rehydrate/dump each project needs, in that
                                 order, for --project project:NAME or --all-projects. The unattended
                                 trigger behind the hourly pdata-sync-hourly ccsched job:
                                 skips an unchanged republish and never overrides a fork.
  pdata migrate-uuid             Convert format 3 (integer id) databases to format 4 (UUID
                                 ids) for --project project:NAME or --all-projects. Dry run unless
                                 --write; run from a plain terminal with no `claude` session.
  pdata migration-notice         Print the migrate-uuid dry run and a framed banner when any
                                 project is still format 3; nothing otherwise. Used by
                                 install-everything.sh; always exits 0.
  update-check status [--refresh] Show the up-to-date check's state (and look up now with
                                 --refresh). Ordinary commands print one stderr line when a
                                 newer release exists; CCST_NO_UPDATE_CHECK=1 turns it off.
  models status                  Show the models the select-agent-model skill was reviewed for.
  models check                   Compare them with the published model list. Exit 0 up to date,
                                 3 the skill needs a review, 4 could not check. Run weekly by
                                 a bundled job; CCST_NO_UPDATE_CHECK=1 turns it off.
  machine-identity show          Print this laptop's resolved machine id and whether it's
                                 confirmed.
  machine-identity confirm       Store this laptop's confirmed machine id (--name NAME), used
                                 by pdata's cross-machine vector clock and `sessions list`.
  migrate ccsched                Migrate ccsched flat-file stores into ccsched.db
                                 (verify + tar-backup old files before removal).
  migrate ccmsg                  Migrate the flat-file message store into ccmsg.db
                                 (verify + tar-backup old files before removal).
  migrate telemetry              Migrate fires.jsonl (+ rotated slots) into
                                 telemetry.db (verify + tar-backup before removal).
  migrate all                    Run every one-shot migration above in sequence.
                                 Run from a plain terminal, not inside Claude Code
                                 — the delete steps are blocked by bash-hard-deny.
  gate log                       List the 8-digit approvals that have been used.
  gate verify                    Check that every action on the required list still needs a code.
  gate setup-phone               Set up approval of 8-digit codes from your phone, with questions.
                                 Only in your own terminal, not in a session.
  gate install-hooks             Add the git hooks that keep sessions off protected branches to
                                 your repositories (dry run without --apply); uninstall-hooks
                                 removes them.
  claude-md install [--section ID]  Add/update the managed section(s) in
                                 ~/.claude/CLAUDE.md (messaging, workflow, agents,
                                 confirm-gate, date-format). Omit --section for all five.
  claude-md uninstall [--section ID]  Remove the managed section(s) from CLAUDE.md.
  claude-md backups list|show ID  List or print blocks saved before a hand-edited
                                 managed section was overwritten by an install.
  ccsched-jobs install           Register CCST's bundled ccsched jobs (see
                                 lib/scheduler/bundled_jobs.py) if not already present.
                                 Dry run by default; pass --apply to register. An
                                 already-registered job whose fields no longer match its
                                 bundled definition, or that has been disabled, is reported
                                 as such and left untouched, never overwritten.
  install-everything             Run all install steps (skills, hooks, shell,
                                 claude-md, scheduled jobs) then health-check.
                                 Dry run by default; pass --apply to write changes.
  context-override [on|off|status]  Toggle the /context-override flag for the current
                                 session (default: on). See ccst hooks run
                                 context-window-warning.
  self-improvement collect-signals|auto-review|nudge|status|init|record-review
                                 The configuration self-improvement loop: counts-only
                                 signal snapshot, weekly headless proposal-only review
                                 (subscription login, USD 0.50 cap), nudge preview,
                                 state summary, init (creates the backlog that turns
                                 the bundled weekly jobs on) and record-review (run by
                                 the review-session-and-improve-claude-setup skill;
                                 see --help).
"""
from __future__ import annotations

import argparse
import functools
import contextlib
import datetime
import importlib
import json
import math
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn, TextIO, cast

from cc_session_tools import __version__
from cc_session_tools.hooks_install import (
    load_json,
    merge_hook_settings,
    set_gate_failure_mode,
    prune_stale_hooks,
    write_json_atomic,
)
from cc_session_tools.lib import command_recovery, machine_identity, telemetry_store
from cc_session_tools.lib.claude_md_install import OPTIONAL_SECTIONS as CLAUDE_MD_OPTIONAL_SECTIONS
from cc_session_tools.lib.claude_md_install import SECTION_IDS as CLAUDE_MD_SECTION_IDS
from cc_session_tools.lib.claude_md_install import DRIFT_WARNING_MARKER, MarkdownAction, MarkdownResult
from cc_session_tools.lib.hook_registry import HOOK_DESCRIPTIONS, HOOK_VERBS
from cc_session_tools.lib.paths import claude_settings_path
from cc_session_tools.lib.refs import Ref
from cc_session_tools.lib.text_wrap import wrap_block

if TYPE_CHECKING:
    from cc_session_tools.lib import names_migration, names_rewrite
    from cc_session_tools.lib.doctor import CheckResult
    from cc_session_tools.lib.doctor_mutes import Scope, ScopeKind
    # Type-only, so the handler's own lazy `from ... import sync_check` (this file's convention:
    # pdata modules are imported inside the handler that needs them, never at module scope) is
    # still the only runtime import.
    from cc_session_tools.lib.pdata.resolve import RecordPayload
    from cc_session_tools.lib.pdata.sync_check import SyncCheckResult


# ---------- path discovery ----------


def _discover_source_dir() -> Path:
    """Return the bundled skills/ directory.

    skills/ is packaged inside cc_session_tools (declared as package-data in
    pyproject.toml), so it sits at the same relative depth from this module
    whether cc_session_tools is an editable source checkout or an installed
    wheel: src/cc_session_tools/cli/ccst.py -> ../skills. No install-location
    fallback is needed - a fallback here would just mask a broken install.
    """
    candidate = Path(__file__).resolve().parent.parent / "skills"
    if candidate.is_dir():
        return candidate
    raise FileNotFoundError(
        "Cannot locate bundled skills/ directory. "
        "Run from the source tree or use --source to specify the path explicitly."
    )


def _discover_bundle() -> Path:
    """Return the bundled config/hooks-bundle.json path.

    config/ is packaged inside cc_session_tools the same way skills/ is (see
    _discover_source_dir) - src/cc_session_tools/cli/ccst.py -> ../config.
    """
    candidate = Path(__file__).resolve().parent.parent / "config" / "hooks-bundle.json"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(
        "Cannot locate bundled config/hooks-bundle.json. "
        "Run from the source tree or use --source to specify the path explicitly."
    )


def _print_post_migration_skill_reminders(
    project_root: Path, *labeled_skills: tuple[str, str]
) -> None:
    """Print one "<label>: <skill-name>" reminder per (label, skill) pair, each followed by a
    line telling the user to run it in a fresh context rooted at project_root.

    Each skill's Step 1 checks that cwd is the project root and aborts otherwise, so a bare skill
    name invites running it inline in whatever session called `ccst pdata init` - the wrong cwd,
    and the wrong context: the fresh-context requirement protects against an orchestrating
    session rationalizing away a stale reference it half-remembers writing earlier in the same
    conversation. A dispatched Agent subagent whose prompt starts with a `cd` into project_root
    gets that same benefit as a new Claude Code session, so both are offered.
    """
    for label, skill in labeled_skills:
        print(f"{label}: {skill}")
        print(
            f"  Run it in a fresh context rooted at {project_root}: dispatch an Agent subagent "
            f"whose prompt starts with `cd {project_root}`, or start a new Claude Code session "
            f"there - not inline in this session."
        )


# ---------- skills install ----------


class SkillAction(str, Enum):
    CREATE = "create"
    ALREADY_CORRECT = "already-correct"
    WRONG_TARGET = "wrong-target"
    NON_SYMLINK_EXISTS = "non-symlink-exists"


def _discover_skills(source_dir: Path) -> list[Path]:
    """Return immediate subdirs of source_dir that contain a SKILL.md file."""
    skills: list[Path] = []
    for entry in sorted(source_dir.iterdir()):
        if entry.is_dir() and (entry / "SKILL.md").is_file():
            skills.append(entry)
    return skills


def _decide_action(skill_src: Path, target_dir: Path) -> tuple[SkillAction, Path]:
    """Decide what action to take for a single skill."""
    dest = target_dir / skill_src.name
    if not dest.exists() and not dest.is_symlink():
        return SkillAction.CREATE, dest
    if dest.is_symlink():
        if dest.resolve() == skill_src.resolve():
            return SkillAction.ALREADY_CORRECT, dest
        return SkillAction.WRONG_TARGET, dest
    # exists and is not a symlink
    return SkillAction.NON_SYMLINK_EXISTS, dest


@dataclass(frozen=True)
class StaleSkillSymlink:
    dest: Path
    target: Path


def _find_stale_skill_symlinks(source_dir: Path, target_dir: Path) -> list[StaleSkillSymlink]:
    """Return every symlink under target_dir left behind by a rename or removal from
    source_dir: dangling (its target no longer exists) AND created by a previous install from
    source_dir (its stored target's parent resolves to source_dir). `ccst skills install` only
    ever creates symlinks for skills currently in source_dir, so a name it no longer bundles is
    never revisited by the create/repoint loop above — this is the matching subtractive pass.

    A dangling symlink pointing somewhere other than source_dir is not ours to remove (e.g. a
    user's own broken symlink), and neither is a non-symlink entry — both are left untouched.
    """
    if not target_dir.is_dir():
        return []
    resolved_source = source_dir.resolve()
    stale: list[StaleSkillSymlink] = []
    for entry in sorted(target_dir.iterdir()):
        if not entry.is_symlink() or entry.exists():
            continue
        raw_target = Path(os.readlink(entry))
        target = raw_target if raw_target.is_absolute() else (entry.parent / raw_target)
        if target.parent.resolve() != resolved_source:
            continue
        stale.append(StaleSkillSymlink(dest=entry, target=target))
    return stale


def _cmd_skills_install(args: argparse.Namespace) -> int:
    # Resolve source
    if args.source:
        source_dir = Path(args.source)
    else:
        try:
            source_dir = _discover_source_dir()
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    if not source_dir.is_dir():
        print(f"error: source directory not found: {source_dir}", file=sys.stderr)
        return 1

    target_dir = Path(args.target) if args.target else (Path.home() / ".claude" / "skills")

    skills = _discover_skills(source_dir)
    if not skills:
        print(f"No skills found in {source_dir} (no subdirectories with SKILL.md).")
        return 0

    decisions: list[tuple[SkillAction, Path, Path]] = []
    for skill_src in skills:
        action, dest = _decide_action(skill_src, target_dir)
        decisions.append((action, skill_src, dest))

    # Print table
    col_w = max(len(s.name) for _, s, _ in decisions)
    print(f"{'Skill':<{col_w}}  Action")
    print(f"{'-' * col_w}  {'-' * 20}")
    for action, skill_src, dest in decisions:
        print(f"{skill_src.name:<{col_w}}  {action.value}")

    stale = _find_stale_skill_symlinks(source_dir, target_dir)
    if stale:
        print("\nStale symlink(s) (skill no longer bundled):")
        for entry in stale:
            print(f"  {entry.dest.name} -> {entry.target}")

    if not args.apply:
        print(f"\nDry run — re-run with --apply to create symlinks in {target_dir}")
        if stale:
            print(f"({len(stale)} stale symlink(s) above would also be removed)")
        return 0

    # Perform writes
    linked: list[Path] = []
    skipped: list[Path] = []
    failed: list[Path] = []
    target_dir.mkdir(parents=True, exist_ok=True)

    for action, skill_src, dest in decisions:
        if action == SkillAction.ALREADY_CORRECT:
            skipped.append(dest)
            continue

        if action == SkillAction.NON_SYMLINK_EXISTS and not args.force:
            print(
                f"error: {dest} exists and is not a symlink; use --force to move it aside",
                file=sys.stderr,
            )
            failed.append(dest)
            continue

        # WRONG_TARGET: dest is a symlink we manage (created by a previous
        # install), so repointing it is safe without --force — no user data
        # at risk, unlike NON_SYMLINK_EXISTS above.

        # Move aside existing non-symlink or wrong-target symlink
        if dest.exists() or dest.is_symlink():
            if action == SkillAction.NON_SYMLINK_EXISTS:
                timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
                backup = dest.parent / f"{dest.name}.bak-{timestamp}"
                dest.rename(backup)
                print(f"  moved aside: {dest.name} -> {backup.name}")
            else:
                # wrong-target symlink — just unlink
                dest.unlink()

        dest.symlink_to(skill_src)
        linked.append(dest)
        print(f"  linked: {dest} -> {skill_src}")

    pruned: list[Path] = []
    for entry in stale:
        entry.dest.unlink()
        pruned.append(entry.dest)
        print(f"  removed stale: {entry.dest}")

    print()
    if linked:
        print(f"Linked {len(linked)} skill(s) in {target_dir}")
    if skipped:
        print(f"Skipped {len(skipped)} (already correct)")
    if pruned:
        print(f"Removed {len(pruned)} stale symlink(s) no longer bundled")
    if not linked and not skipped and not pruned and not failed:
        print(f"Nothing to do in {target_dir}")

    if failed:
        print(
            f"\n{len(failed)} skill(s) could not be installed — see errors above",
            file=sys.stderr,
        )
        return 1

    return 0


# ---------- skills uninstall ----------


def _cmd_skills_uninstall(args: argparse.Namespace) -> int:
    """Remove bundled skill symlinks from the target directory."""
    # Resolve the bundled source for validation
    try:
        source_dir = _discover_source_dir()
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    target_dir = Path(args.target) if args.target else (Path.home() / ".claude" / "skills")
    if not target_dir.is_dir():
        print(f"No skills directory found at {target_dir} — nothing to do.")
        return 0

    bundled_skills = {s.name: s for s in _discover_skills(source_dir)}

    # If --skill was given, narrow to that one
    if args.skill:
        if args.skill not in bundled_skills:
            print(
                f"error: {args.skill!r} is not a known bundled skill. "
                f"Known: {', '.join(sorted(bundled_skills))}",
                file=sys.stderr,
            )
            return 1
        candidates = {args.skill: bundled_skills[args.skill]}
    else:
        candidates = bundled_skills

    removals: list[Path] = []
    errors = False

    for skill_name, skill_src in sorted(candidates.items()):
        dest = target_dir / skill_name
        if not dest.exists() and not dest.is_symlink():
            print(f"  skip: {skill_name} — not installed")
            continue
        if not dest.is_symlink():
            if not args.force:
                print(
                    f"  skip: {skill_name} — exists but is not a symlink; use --force to remove",
                    file=sys.stderr,
                )
                errors = True
                continue
        removals.append(dest)
        print(f"  - {dest}")

    if not removals:
        print("Nothing to remove.")
        return 1 if errors else 0

    if not args.apply:
        print(f"\nDry run — re-run with --apply to remove {len(removals)} symlink(s)")
        return 0

    for dest in removals:
        dest.unlink(missing_ok=True)
    print(f"\nRemoved {len(removals)} symlink(s) from {target_dir}")
    return 1 if errors else 0


# ---------- gate ----------


def _gate_offer_call(args: argparse.Namespace) -> dict[str, object]:
    """The hook input for the call the offer is for. Raises ValueError."""
    if args.command is not None:
        call: object = {"tool_name": "Bash", "tool_input": {"command": args.command}}
    else:
        text = sys.stdin.read() if args.call_file == "-" else Path(args.call_file).read_text(encoding="utf-8")
        call = json.loads(text)
    if not (
        isinstance(call, dict)
        and set(call) == {"tool_name", "tool_input"}
        and isinstance(call["tool_name"], str)
        and isinstance(call["tool_input"], dict)
    ):
        raise ValueError('the call must be a JSON object with "tool_name" and an object "tool_input"')
    if re.fullmatch(r"[A-Za-z0-9_.-]+", call["tool_name"]) is None:
        raise ValueError(f"{call['tool_name']!r} is not the name of a tool")
    # The hook is given the folder without links, and the folder is part of the approval line.
    folder = os.path.realpath(args.folder or os.getcwd())
    return {**call, "cwd": folder, "session_id": os.environ.get("CLAUDE_CODE_SESSION_ID", "")}


def _cmd_gate_offer(args: argparse.Namespace) -> int:
    from hooks import confirm_8digit

    try:
        call = _gate_offer_call(args)
    except (OSError, ValueError) as exc:
        print(f"ccst gate offer: {exc}", file=sys.stderr)
        return 2
    need = confirm_8digit.classify(call, *confirm_8digit.settings_from_env())
    if isinstance(need, confirm_8digit.Free):
        print("No code is needed for this call.")
        return 0
    if isinstance(need, confirm_8digit.Refused):
        print(f"No code unlocks this call: {need.detail}", file=sys.stderr)
        return 1
    print(confirm_8digit.offer_for(need, call))
    return 0


def _cmd_gate_wait(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import approval_service, gate_settings

    try:
        with gate_settings.applied():
            return _gate_wait(args)
    except gate_settings.Unusable as exc:
        print(f"ccst gate wait: nothing was asked: {exc}", file=sys.stderr)
        return approval_service.COULD_NOT_ASK


def _gate_wait(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import approval_service
    from hooks import remote_approval
    from hooks.transcript import session_name

    settings = remote_approval.parse_settings(os.environ)
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if settings.service is None:
        reason = settings.problem or "no approval service is set in ~/.claude/settings.json or a managed-settings.json file"
        print(f"ccst gate wait: {reason}. See docs/approve-from-your-phone.md.", file=sys.stderr)
        return approval_service.COULD_NOT_ASK
    try:
        request = approval_service.find_request(session_id, args.code, typed_codes=settings.typed_codes)
        name = session_name(session_id)
        call = approval_service.http_call(settings.service)
    except (ValueError, approval_service.ServiceError, sqlite3.Error) as exc:
        print(f"ccst gate wait: nothing was asked: {exc}", file=sys.stderr)
        return approval_service.COULD_NOT_ASK
    code = approval_service.wait(request, name, args.context, settings.service, call)
    if code == approval_service.COULD_NOT_ASK and settings.typed_codes:
        print("The user can still approve by typing the code in this conversation, in a terminal session.")
    return code


def _cmd_gate_answers(limit: int) -> int:
    from hooks.gate_ledger import recent_answers

    answers = recent_answers(limit)
    if not answers:
        print("No answers have been received from an approval service.")
        return 0
    for row in answers:
        # Anyone can write this table; only the gate decides what counts, so show what it holds.
        try:
            state = json.loads(row["payload"])["state"]
        except (ValueError, KeyError, TypeError):
            state = "unreadable"
        print(f"{row['received_at'][:19]}  {row['code']}  {state}")
    return 0


def _cmd_gate_asked(limit: int) -> int:
    from cc_session_tools.lib.approval_service import asked_text
    from hooks.gate_ledger import recent_requests

    requests = recent_requests(limit)
    if not requests:
        print("An approval service has not been asked anything.")
        return 0
    for row in requests:
        print(f"{row['asked_at'][:19]}  {row['code']}  {asked_text(row['words'])}")
    return 0


def _cmd_gate_log(args: argparse.Namespace) -> int:
    from hooks.gate_ledger import recent_uses

    if args.answers:
        return _cmd_gate_answers(args.limit)
    if args.asked:
        return _cmd_gate_asked(args.limit)
    uses = recent_uses(args.limit)
    if not uses:
        print("No approvals have been used.")
        return 0
    for row in uses:
        print(f"{row['used_at'][:19]}  {row['session_id'][:8]}  {row['line']}")
    return 0


def _cmd_gate_pre_push(_args: argparse.Namespace) -> int:
    from hooks.pre_push import check_push

    refusal = check_push(
        sys.stdin.read(), os.environ, datetime.datetime.now(datetime.timezone.utc), os.getcwd()
    )
    if refusal is None:
        return 0
    print(refusal, file=sys.stderr)
    return 1


def _cmd_gate_pre_commit(_args: argparse.Namespace) -> int:
    from hooks.pre_commit import check_commit

    refusal = check_commit(os.environ, os.getcwd())
    if refusal is None:
        return 0
    print(refusal, file=sys.stderr)
    return 1


def _cmd_gate_git_hooks(args: argparse.Namespace) -> int:
    """`ccst gate install-hooks` and `uninstall-hooks`. A file it cannot write is reported and the
    others are still done; the exit code is then 1."""
    from cc_session_tools.lib import git_hooks
    from cc_session_tools.lib.git_hooks import State

    shared = git_hooks.shared_folder()
    root = git_hooks.usable_root(os.environ.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"))
    if root is None:
        problem = "CLAUDE_SESSION_TOOLS_REPO_ROOT must name the folder your repositories are in"
        if shared is None:
            print(f"ccst gate: {problem}", file=sys.stderr)
            return 1
        print(f"{problem}, so no repositories were looked at.")

    def change(path: Path, done: str, action: Callable[[Path], None]) -> bool:
        try:
            action(path)
        except OSError as exc:
            print(f"FAILED  {path}: {exc.strerror}")
            return False
        print(f"{done}  {path}")
        return True

    def add_check(path: Path) -> None:
        print(f"copy of your hook: {git_hooks.add_check(path)}")

    ok = True
    pending = False
    if args.verb == "uninstall-hooks":
        for path in git_hooks.written(root):
            if args.apply:
                ok &= change(path, "removed", Path.unlink)
            else:
                pending = True
                print(f"would remove  {path}")
        for path in git_hooks.edited():
            if args.apply:
                ok &= change(path, "removed the check from", git_hooks.remove_check)
            else:
                pending = True
                print(f"would remove the check from  {path}")
        places = [str(shared)] if shared else []
        places += [f"the repositories directly under {root}"] if root else []
        print(f"Looked in {' and '.join(places)}.")
        if args.apply and not git_hooks.switched_off():
            print("The next upgrade adds them again unless CCST_GIT_HOOKS=0 is set.")
    else:
        if shared:
            print(f"Your global core.hooksPath is {shared}. Hooks there act in every repository that does not set its own.")
        hooks = git_hooks.survey(root)
        written = set()
        if args.apply:
            for hook in hooks:
                if hook.state in (State.MISSING, State.OUTDATED):
                    ok &= change(hook.path, "added" if hook.state is State.MISSING else "updated", git_hooks.add)
                elif hook.state is State.EDITABLE:
                    ok &= change(hook.path, "added the check to", add_check)
                else:
                    continue
                written.add(hook.path)
            hooks = git_hooks.survey(root)  # one hook can be a link to another
        for hook in hooks:
            name = hook.path.name
            if hook.path in written:
                continue
            if hook.state is State.OTHER:
                print(f"yours, not changed  {hook.path}\n    If it is a shell script, make it executable and put near its top:")
                print(f"\n{git_hooks.lines_to_add(name)}")  # not indented: a here-document ends only at a line start
            elif hook.state is State.NOT_OURS:
                print(f"not added  {hook.path}\n    The installer does not write to this folder. To add the hook, create the file, executable, with:")
                print(f"\n{git_hooks.hook_text(name)}")
            elif hook.state is State.UNKNOWN:
                print(f"skipped, git cannot read it  {hook.path}")
            else:
                pending |= hook.state in (State.MISSING, State.OUTDATED, State.EDITABLE)
                print(f"{hook.state.value}  {hook.path}")
    if pending:
        print("Nothing was changed. Add --apply to do this.")
    return 0 if ok else 1


def _git_hooks_step(args: argparse.Namespace) -> int:
    """The step of install-everything: adds the missing hooks, and the check to the user's shared ones, and counts
    the rest. It reports problems but does not fail the run: one repository that cannot be written to must not
    mark the whole install as failed.

    Unlike `ccst gate install-hooks` it runs without being asked for, so it leaves to that command the push hook
    where the push check does nothing (Git LFS refuses to add its own beside one).
    """
    from cc_session_tools.lib import git_hooks
    from cc_session_tools.lib.confirm_gate_exceptions import SHELL_ACTIONS_ENV_VAR, parse_shell_kinds

    shared = git_hooks.shared_folder()
    root = git_hooks.usable_root(os.environ.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"))
    if root is None:
        print("CLAUDE_SESSION_TOOLS_REPO_ROOT does not name a folder that can be read: no repositories were looked at")
    no_folder = shared is not None and not shared.is_dir()
    push_too = "1" in git_hooks.configured("CCST_GIT_HOOKS") or any(
        "publish" in parse_shell_kinds(value).kinds for value in git_hooks.configured(SHELL_ACTIONS_ENV_VAR)
    )
    hooks = git_hooks.survey(root)
    to_write = [
        hook for hook in hooks
        if hook.state is git_hooks.State.OUTDATED
        or hook.state is git_hooks.State.MISSING
        and (push_too or hook.path.name != "pre-push")
        or hook.state is git_hooks.State.EDITABLE
    ]
    added = checked = failed = 0
    for hook in to_write:
        path, new, theirs = hook.path, hook.state is git_hooks.State.MISSING, hook.state is git_hooks.State.EDITABLE
        if not args.apply:
            print(f"  would {'add the check to' if theirs else 'add' if new else 'update'}: {path}")
            continue
        try:
            if theirs:
                print(f"  copy of your hook: {git_hooks.add_check(path)}")
            else:
                git_hooks.add(path)
        except OSError as exc:
            failed += 1
            print(f"  FAILED: {path}: {exc.strerror}")
        else:
            added += new
            checked += theirs
            print(f"  {'added the check to' if theirs else 'added' if new else 'updated'}: {path}")
    notes = []
    if done := [f"{added} hook(s)"] * bool(added) + [
        f"the check to {checked} existing hook(s) of yours in {shared} (copies in {git_hooks.backup_folder()})"
    ] * bool(checked):
        notes.append(
            f"added {' and '.join(done)}, to keep sessions from changing a protected branch "
            "(to undo: CCST_GIT_HOOKS=0, then `ccst gate uninstall-hooks --apply`)"
        )
    if no_folder and shared and shared.is_dir():
        notes.append(
            f"created {shared}, which your global core.hooksPath names and which did not exist; "
            "if you had hooks of your own there, restore them"
        )
    if failed:
        notes.append(f"{failed} could not be written, see `ccst gate install-hooks --apply`")
    if args.apply:
        hooks = git_hooks.survey(root)  # one hook can be a link to another
    # An editable one was reported above, as failed or as what an install would do.
    if unguarded := git_hooks.unguarded([hook for hook in hooks if hook.state is not git_hooks.State.EDITABLE]):
        notes.append(f"{len(unguarded)} existing commit hook(s) of yours need a line, shown by `ccst gate install-hooks`")
    print(f"{git_hooks.NOTE} {'; '.join(notes)}" if notes else "  nothing to add" if not to_write else "")
    return 0


def _install_git_ignore(*, apply: bool) -> bool:
    """Bring the block in the user's global git ignore file up to date. False when that cannot be done."""
    from cc_session_tools.lib import global_ignore
    from cc_session_tools.lib.global_ignore import NOTE, State

    try:
        change = global_ignore.plan()
        if change.state is State.CURRENT:
            print(f"  up to date: {change.path}")
            return True
        dumps = global_ignore.tracked([global_ignore.DUMPS], change.new)
        for folder in dumps.found:
            print(
                f"{NOTE} {folder} keeps {global_ignore.DUMPS} in git, and new files there will now be left out. To keep them, add "
                f"the line !{global_ignore.DUMPS} to {folder / '.gitignore'}"
            )
        for folder in dumps.not_checked:
            print(
                f"{NOTE} {folder} was not checked: it cannot be listed, or git gives no answer there. If it keeps {global_ignore.DUMPS} in git, "
                f"add the line !{global_ignore.DUMPS} to its .gitignore"
            )
        if not apply:
            new = change.state is State.MISSING
            print(f"  would {'add' if new else 'update'} the block {'to' if new else 'in'} {change.path}:\n")
            print(global_ignore.block())
            if change.state is State.EDITED:
                print("  It was edited by hand. A copy will keep the edits.")
            return True
        change, copy = global_ignore.update()
    except (global_ignore.Problem, OSError) as exc:
        print(f"{NOTE} not written: {exc}")
        return False
    if change.state is State.CURRENT:  # another ccst was faster
        print(f"  up to date: {change.path}")
        return True
    new, edited = change.state is State.MISSING, change.state is State.EDITED
    print(
        f"{NOTE} {'added a block to' if new else 'updated the block in'} {change.path}, so that git leaves out the files that ccst "
        "makes, such as cc-sessions/"
        + (". The block was edited by hand: put lines of your own outside it" if edited else "")
        + (f". The old file is in {copy}" if copy else "")
        + f" (to undo: {global_ignore.SWITCH}=0, then `ccst git-ignore uninstall --apply`)"
    )
    return True


def _git_ignore_step(args: argparse.Namespace) -> int:
    """The step of install-everything. It reports a problem but does not fail the run: only the user can repair the file."""
    _install_git_ignore(apply=args.apply)
    return 0


def _cmd_git_ignore(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import global_ignore

    if args.verb == "install":
        done = _install_git_ignore(apply=args.apply)
    else:
        done = _uninstall_git_ignore(apply=args.apply)
        if done and args.apply and not global_ignore.switched_off():
            print(f"The next upgrade adds it again unless {global_ignore.SWITCH}=0 is set.")
    if not args.apply:
        print("Nothing was changed. Add --apply to do this.")
    return 0 if done else 1


def _uninstall_git_ignore(*, apply: bool) -> bool:
    from cc_session_tools.lib import global_ignore

    try:
        change, copy = global_ignore.update(remove=True) if apply else (global_ignore.plan(remove=True), None)
        if change.state is global_ignore.State.MISSING:
            print(f"no block in {change.path}")
        else:
            print(
                f"{'removed' if apply else 'would remove'} the block from {change.path}"
                + (". It was edited by hand, and those lines go too" if change.state is global_ignore.State.EDITED else "")
                + (f". The old file is in {copy}" if apply else ". A copy of the file will be kept")
            )
    except (global_ignore.Problem, OSError) as exc:
        print(f"not removed: {exc}")
        return False
    return True


def _cmd_tf_review(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import tf_guard

    try:
        print(tf_guard.review(args.program, args.chdir, args.plan))
    except tf_guard.GuardError as error:
        print(f"ccst tf review: {error}", file=sys.stderr)
        return 1
    return 0


def _cmd_tf_apply(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import tf_guard

    try:
        stated = tf_guard.Removals(
            args.creates, args.updates, tuple(args.destroys), tuple(args.replaces), tuple(args.forgets),
            args.imports, args.moves,
        )
        return tf_guard.apply(args.program, args.chdir, args.plan, args.sha256, stated)
    except tf_guard.GuardError as error:
        print(f"ccst tf apply: nothing applied: {error}", file=sys.stderr)
        return 1


def _project_dirs() -> list[Path]:
    """Every project folder under the configured session roots."""
    roots = [os.environ.get(v) for v in ("CLAUDE_SESSION_TOOLS_REPO_ROOT", "CLAUDE_SESSION_TOOLS_PROJ_ROOT")]
    return [d for root in roots if root and Path(root).is_dir() for d in sorted(Path(root).iterdir()) if d.is_dir()]


def _cmd_gate_verify(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import gate_verify

    path = Path(args.required) if args.required else gate_verify.required_file()
    if not path.exists():
        print(f"No list of actions that need a code at {path}.")
        return 0 if args.if_configured else 1
    try:
        results = gate_verify.verify_cases(
            gate_verify.load_cases(path),
            Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
            _project_dirs(),
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for result in results:
        print(f"{'OK  ' if result.ok else 'FAIL'}  {result.name}: {result.detail}")
    failed = sum(not r.ok for r in results)
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


# ---------- hooks install ----------


def _cmd_hooks_install(args: argparse.Namespace) -> int:
    # Resolve source path
    if args.source:
        source_path = Path(args.source)
    else:
        try:
            source_path = _discover_bundle()
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    target_path = Path(args.target)

    if not source_path.exists():
        print(f"error: source not found: {source_path}", file=sys.stderr)
        return 1

    source = load_json(source_path)

    # --hook selector: filter the bundle to just the named hook
    if args.hook:
        filtered = _filter_bundle_to_hook(source, args.hook)
        if filtered is None:
            known = _list_bundle_hook_names(source)
            print(
                f"error: hook {args.hook!r} not found in bundle. "
                f"Known hooks: {', '.join(sorted(known))}",
                file=sys.stderr,
            )
            return 1
        source = filtered

    target = load_json(target_path) if target_path.exists() else {}

    # Prune before merging: a rename (old name removed, new name added in the
    # same release) must drop the dead entry in the same pass that adds its
    # replacement, or the upgrade leaves both registered and the dead one
    # fires on every event it was bound to.
    pruned, removals = prune_stale_hooks(target)
    merged, additions = merge_hook_settings(source_settings=source, target_settings=pruned)
    merged, failure_mode_changed = set_gate_failure_mode(merged)

    inventory = _bundle_inventory(source)
    added_keys = {(a.event, a.matcher, a.command) for a in additions}
    _print_hooks_install_table(inventory, added_keys)

    if removals:
        print("\nStale entries in settings.json naming a hook this CCST no longer has:")
        for r in removals:
            matcher_label = f" [{r.matcher}]" if r.matcher else ""
            print(f"  - remove  {r.event}{matcher_label}: {r.command}")

    if merged != pruned and not additions and not failure_mode_changed:
        print("\nLengthening the bash-hard-deny hook's timeout, which now includes the security review.")

    if failure_mode_changed:
        print("\n8-digit gate: updating whether a failed or timed-out check blocks the call (onFailure).")

    if merged == target:
        print("\nAlready up to date — nothing to add.")
        return 0

    if args.apply:
        write_json_atomic(target_path, merged)
        print(f"\nWrote {target_path}")
    else:
        print(f"\nDry run — re-run with --apply to write {target_path}")

    return 0


def _bundle_inventory(bundle: dict[str, Any]) -> list[tuple[str, str, str | None, str]]:
    """Return [(hook_name, event, matcher, command)] for every hook in the bundle.

    For commands matching ``ccst hooks run <name>``, ``hook_name`` is ``<name>``.
    For other commands (custom --source), ``hook_name`` is the command itself.
    """
    prefix = "ccst hooks run "
    out: list[tuple[str, str, str | None, str]] = []
    for event, blocks in bundle.get("hooks", {}).items():
        for block in blocks:
            matcher = block.get("matcher")
            for h in block.get("hooks", []):
                cmd = h.get("command", "")
                if cmd.startswith(prefix):
                    name = cmd[len(prefix):].strip() or cmd
                else:
                    name = cmd
                if cmd:
                    out.append((name, event, matcher, cmd))
    out.sort(key=lambda r: r[0])
    return out


def _format_hooks_install_records(
    inventory: list[tuple[str, str, str | None, str]],
    added_keys: set[tuple[str, str | None, str]],
) -> str:
    """One record per hook: a `name  status` header, an indented `Events:` line, then the
    indented, terminal-width-wrapped description. Records are separated by a blank line.

    A hook registered for several events is one record; when only some of its registrations
    would be added, those events carry a `(new)` marker. Order follows the inventory (sorted by
    hook name).
    """
    by_hook: dict[str, list[tuple[bool, str]]] = {}
    for name, event, matcher, cmd in inventory:
        event_label = f"{event}[{matcher}]" if matcher else event
        by_hook.setdefault(name, []).append(((event, matcher, cmd) in added_keys, event_label))

    records: list[str] = []
    for name, registrations in by_hook.items():
        any_new = any(is_new for is_new, _ in registrations)
        mixed = any_new and not all(is_new for is_new, _ in registrations)
        status = "install" if any_new else "already-installed"
        events = ", ".join(
            f"{label} (new)" if mixed and is_new else label for is_new, label in registrations
        )
        lines = [f"{name}  {status}", wrap_block(f"Events: {events}")]
        description = HOOK_DESCRIPTIONS.get(name, "")
        if description:
            lines.append(wrap_block(description))
        records.append("\n".join(lines))
    return "\n\n".join(records)


def _print_hooks_install_table(
    inventory: list[tuple[str, str, str | None, str]],
    added_keys: set[tuple[str, str | None, str]],
) -> None:
    """Print the per-hook install records to stdout."""
    if inventory:
        print(_format_hooks_install_records(inventory, added_keys))


def _list_bundle_hook_names(bundle: dict[str, Any]) -> list[str]:
    """Return the list of hook names (the <name> in ccst hooks run <name>) in the bundle."""
    names: list[str] = []
    prefix = "ccst hooks run "
    for _event, blocks in bundle.get("hooks", {}).items():
        for block in blocks:
            for hook_entry in block.get("hooks", []):
                cmd = hook_entry.get("command", "")
                if cmd.startswith(prefix):
                    name = cmd[len(prefix):].strip()
                    if name and name not in names:
                        names.append(name)
    return names


def _filter_bundle_to_hook(bundle: dict[str, Any], hook_name: str) -> dict[str, Any] | None:
    """Return a single-entry bundle dict containing only the named hook, or None."""
    prefix = "ccst hooks run "
    target_cmd = f"{prefix}{hook_name}"
    filtered_hooks: dict[str, Any] = {}

    for event, blocks in bundle.get("hooks", {}).items():
        for block in blocks:
            matching_entries = [
                h for h in block.get("hooks", [])
                if h.get("command") == target_cmd
            ]
            if matching_entries:
                new_block: dict[str, Any] = {"hooks": matching_entries}
                if "matcher" in block:
                    new_block["matcher"] = block["matcher"]
                filtered_hooks.setdefault(event, []).append(new_block)

    if not filtered_hooks:
        return None
    return {"hooks": filtered_hooks}


# ---------- hooks uninstall ----------


def _cmd_hooks_uninstall(args: argparse.Namespace) -> int:
    """Remove hook entries from settings.json."""
    target_path = Path(args.target)

    if not target_path.exists():
        print(f"No settings.json found at {target_path} — nothing to do.")
        return 0

    settings = load_json(target_path)
    hook_name: str | None = args.hook

    removed: list[tuple[str, str | None, str]] = []  # (event, matcher, command)
    new_settings = _remove_hooks(settings, hook_name, removed)

    if not removed:
        if hook_name:
            print(f"No entries for {hook_name!r} found in {target_path}.")
        else:
            print(f"No ccst hook entries found in {target_path}.")
        return 0

    for event, matcher, command in removed:
        matcher_label = f" [{matcher}]" if matcher else ""
        print(f"  - {event}{matcher_label}: {command}")

    if args.apply:
        write_json_atomic(target_path, new_settings)
        print(f"\nWrote {target_path}")
    else:
        print(f"\nDry run — re-run with --apply to write {target_path}")

    return 0


def _remove_hooks(
    settings: dict[str, Any],
    hook_name: str | None,
    removed: list[tuple[str, str | None, str]],
) -> dict[str, Any]:
    """Return a copy of settings with matching ccst hooks removed.

    Appends removed entries to ``removed`` as (event, matcher, command).
    Removes empty blocks and empty event lists.
    """
    import copy

    result = copy.deepcopy(settings)
    hooks_section = result.get("hooks", {})
    prefix = "ccst hooks run "
    target_cmd = f"{prefix}{hook_name}" if hook_name else None

    events_to_delete = []
    for event, blocks in hooks_section.items():
        blocks_to_delete = []
        for block_idx, block in enumerate(blocks):
            matcher = block.get("matcher")
            kept_hooks = []
            for hook_entry in block.get("hooks", []):
                cmd = hook_entry.get("command", "")
                should_remove = (
                    (target_cmd is not None and cmd == target_cmd)
                    or (target_cmd is None and cmd.startswith(prefix))
                )
                if should_remove:
                    removed.append((event, matcher, cmd))
                else:
                    kept_hooks.append(hook_entry)
            block["hooks"] = kept_hooks
            if not kept_hooks:
                blocks_to_delete.append(block_idx)

        # Remove empty blocks (in reverse order to preserve indices)
        for idx in reversed(blocks_to_delete):
            blocks.pop(idx)

        if not blocks:
            events_to_delete.append(event)

    for event in events_to_delete:
        del hooks_section[event]

    if not hooks_section and "hooks" in result:
        del result["hooks"]

    return result


# ---------- doctor ----------


def _doctor_usage_error(message: str) -> NoReturn:
    print(f"ccst doctor: {message}", file=sys.stderr)
    raise SystemExit(2)


def _mute_scope(args: argparse.Namespace, check: str, stored: list[str]) -> Scope | None:
    """The repository or project that --repo or --project names, or None without either.

    *stored* holds the mutes there are, so that one for a repository that is gone can be un-muted."""
    from cc_session_tools.lib import projects
    from cc_session_tools.lib.doctor import SCOPED_CHECKS
    from cc_session_tools.lib.doctor_mutes import Scope

    named: Ref | str | None = args.repo if args.repo is not None else args.project
    if named is None:
        return None
    kind: ScopeKind = "project" if isinstance(named, Ref) and named.kind == "project" else "repo"
    if check not in SCOPED_CHECKS[kind]:
        _doctor_usage_error(f"--{kind} works only with: {', '.join(SCOPED_CHECKS[kind])}")
    unmuting = args.unmute is not None
    if not isinstance(named, Ref) or named.kind == "repo":
        return _muted_repo(named, check, stored) if unmuting else _repo_to_mute(named, check)
    if not unmuting and (problem := projects.unknown_project(named)):
        _doctor_usage_error(problem)
    return Scope("project", named.name)


def _repo_path(repo: Ref | str) -> Path | None:
    """The resolved folder of a repository given by path, or by name under the repository root."""
    from cc_session_tools.lib import git_hooks

    if isinstance(repo, str):
        try:
            return Path(repo).expanduser().resolve()
        except RuntimeError:
            _doctor_usage_error(f"{repo!r}: there is no such user")
    root = git_hooks.usable_root(os.environ.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"))
    return (root / repo.name).resolve() if root else None


def _repo_to_mute(repo: Ref | str, check: str) -> Scope:
    from cc_session_tools.lib import git_hooks
    from cc_session_tools.lib.doctor_mutes import Scope

    root = git_hooks.usable_root(os.environ.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"))
    path = _repo_path(repo)
    if path is None or path not in {folder.resolve() for folder in git_hooks.repositories(root)}:
        where = str(root) if root else "CLAUDE_SESSION_TOOLS_REPO_ROOT, which is not set or cannot be read"
        _doctor_usage_error(f"{repo} is not a repository directly under {where}; {check} reads only those")
    used = [hook for hook in git_hooks.survey(root) if path in hook.repos]
    if not used:
        _doctor_usage_error(
            f"{repo} takes its hooks from {git_hooks.shared_folder()}, which your other repositories use too. "
            f"Mute {check} without --repo, or add the check to that hook"
        )
    if others := sorted({other.name for hook in used for other in hook.repos} - {path.name}):
        print(f"Its hooks are also used by {', '.join(others)}: a problem in them is left out once those are muted too.")
    return Scope("repo", str(path))


def _muted_repo(repo: Ref | str, check: str, stored: list[str]) -> Scope:
    """The muted repository that *repo* names, also when it no longer exists."""
    from cc_session_tools.lib.doctor_mutes import Scope, split_key

    path = _repo_path(repo)
    scopes = [scope for name, scope in map(split_key, stored) if name == check and scope and scope.kind == "repo"]
    as_listed = Scope("repo", str(repo))  # first: the folder can have become a link to another since
    wanted = as_listed if as_listed in scopes or path is None else Scope("repo", str(path))
    same_name = [scope for scope in scopes if isinstance(repo, Ref) and Path(scope.value).name == repo.name]
    if wanted in scopes or not same_name:
        return wanted
    if len(same_name) > 1:
        _doctor_usage_error(f"more than one muted repository is called {repo}; give its path")
    return same_name[0]


def _shown_mute(key: str) -> str:
    """A stored mute as the arguments that --mute and --unmute take."""
    from cc_session_tools.lib.doctor_mutes import split_key

    check, scope = split_key(key)
    if scope is None:
        return check
    return f"{check} --{scope.kind} {shlex.quote(f'project:{scope.value}' if scope.kind == 'project' else scope.value)}"


def _cmd_doctor(args: argparse.Namespace) -> int:
    """Run the full health-check suite, or a mute/drift sub-mode."""
    from datetime import date

    from cc_session_tools.lib import doctor_mutes
    from cc_session_tools.lib.doctor import filter_unmuted_issues, format_drift_report, format_results

    mutes_path = (
        Path(args.mutes_file) if args.mutes_file else doctor_mutes.default_mutes_path()
    )

    # Mute-management modes short-circuit before running any checks.
    check = args.mute if args.mute is not None else args.unmute
    if check is None and (args.repo is not None or args.project is not None):
        _doctor_usage_error("--repo and --project go with --mute or --unmute")
    mutes = doctor_mutes.load_mutes(mutes_path)
    if check is not None:
        scope = _mute_scope(args, check, list(mutes))
        key = check if scope is None else doctor_mutes.mute_key(check, scope)
        shown = repr(check) if scope is None else f"{check!r} for {scope.kind} {scope.value}"
        if args.mute is not None:
            doctor_mutes.add_mute(mutes_path, key, today=date.today().isoformat())
            print(f"Muted {shown}; 'ccst doctor' will leave it out.")
            return 0
        if doctor_mutes.remove_mute(mutes_path, key):
            print(f"Un-muted {shown}.")
            return 0
        print(f"{shown} was not muted.")
        for other in sorted(k for k in mutes if doctor_mutes.split_key(k)[0] == check):
            print(f"  muted: {_shown_mute(other)}")
        return 1
    if args.list_mutes:
        if not mutes:
            print("No checks are muted.")
            return 0
        for name in sorted(mutes):
            print(f"{_shown_mute(name)}  (muted {mutes[name]})")
        return 0

    results = _health(args, mutes)
    muted = set(mutes)
    unmuted = filter_unmuted_issues(results, muted)

    if args.drift or getattr(args, "mode", None) == "drift":
        report = format_drift_report(unmuted, muted_count=len(muted))
        if report:
            print(report)
        return 1 if unmuted else 0

    print(format_results(results, show_all=getattr(args, "all", False), muted=muted))
    return 1 if unmuted else 0


def _health(args: argparse.Namespace, mutes: dict[str, str]) -> list[CheckResult]:
    """Every result of ``ccst doctor`` for its options *args*."""
    from cc_session_tools.lib import doctor_mutes
    from cc_session_tools.lib.doctor import GIT_COMMIT_HOOKS_CHECK, LegacyMigrationPaths, run_all_checks

    settings_path = Path(args.settings) if args.settings else claude_settings_path()

    try:
        bundle_path = _discover_bundle()
    except FileNotFoundError:
        bundle_path = Path("/dev/null")  # no bundle; doctor will WARN on missing hooks

    try:
        skills_source_dir: Path | None = _discover_source_dir()
    except FileNotFoundError:
        skills_source_dir = None

    skills_target_dir = Path(args.skills_dir) if args.skills_dir else (
        Path.home() / ".claude" / "skills"
    )

    env_vars = {
        "CLAUDE_SESSION_TOOLS_REPO_ROOT": os.environ.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"),
        "CLAUDE_SESSION_TOOLS_PROJ_ROOT": os.environ.get("CLAUDE_SESSION_TOOLS_PROJ_ROOT"),
        "CCST_CONFIRM_8DIGIT_EXCEPTIONS": os.environ.get("CCST_CONFIRM_8DIGIT_EXCEPTIONS"),
        "CCST_CONFIRM_8DIGIT_GATED_TOOLS": os.environ.get("CCST_CONFIRM_8DIGIT_GATED_TOOLS"),
    }

    # The six migrated/new data stores (data-store SQLite uplift). Each accessor
    # resolves its own env-var override; three already return a full file path,
    # the two directory accessors get their .db filename appended.
    from cc_session_tools.lib.scheduler.store import scheduler_dir      # Phase 3 (moved here from .state)
    from cc_session_tools.lib.messaging.store import store_root         # Phase 2
    from cc_session_tools.lib.sessions_db import default_db_path as sessions_db_path  # Phase 4 (full .db path)
    from hooks.gate_ledger import ledger_path as gate_ledger_path
    from hooks.cache import _db_path as command_cache_db_path      # Phase 6 (replaces deleted _DEFAULT_DB)
    from cc_session_tools.lib.claude_flags import _cache_file as claude_flags_file  # Phase 6 (full .json path)
    from cc_session_tools.lib import run_store

    store_paths = {
        "ccmsg": store_root() / "ccmsg.db",
        "ccsched": scheduler_dir() / "ccsched.db",
        "sessions": sessions_db_path(),
        "telemetry": telemetry_store.db_path(),
        "command-cache": command_cache_db_path(),
        "claude-flags": claude_flags_file(),
        "gate": gate_ledger_path(),
        "ccp-runs": run_store.db_path(),
    }

    from cc_session_tools.lib.paths import data_home
    from cc_session_tools.cli.migrate_ccmsg import DEFAULT_OLD_ROOT as ccmsg_old_root
    from cc_session_tools.cli.migrate_ccsched import DEFAULT_OLD_DIR as ccsched_old_dir
    from cc_session_tools.cli.migrate_sessions_db import DEFAULT_MUTES_FILE, DEFAULT_TAGS_DIR
    from cc_session_tools.cli.migrate_telemetry import DEFAULT_OLD_SOURCE_DIR as telemetry_old_dir

    legacy_migration_paths = LegacyMigrationPaths(
        ccmsg_old_root=ccmsg_old_root,
        ccsched_old_dir=ccsched_old_dir,
        tags_dir=DEFAULT_TAGS_DIR,
        mutes_file=DEFAULT_MUTES_FILE,
        telemetry_old_dir=telemetry_old_dir,
        data_home=data_home(),
    )

    from cc_session_tools.lib.pdata import verify as _pdata_verify
    from cc_session_tools.lib.pdata.store import project_folders_roots
    from cc_session_tools.lib import install_sync
    from cc_session_tools.lib.self_improvement import state as self_improvement_state

    return run_all_checks(
        installed_version=__version__,
        settings_path=settings_path,
        bundle_path=bundle_path,
        skills_source_dir=skills_source_dir,
        skills_target_dir=skills_target_dir,
        env=env_vars,
        skip_pypi=args.no_pypi,
        store_paths=store_paths,
        legacy_migration_paths=legacy_migration_paths,
        projects_roots=project_folders_roots(),
        pdata_verify_projects=_pdata_verify.discover_projects(),
        sessions_db_path=store_paths["sessions"],
        synced_version=install_sync.get_synced_version(),
        failed_attempt=install_sync.get_failed_attempt(),
        claude_md_path=Path.home() / ".claude" / "CLAUDE.md",
        self_improvement_backlog=self_improvement_state.backlog_path(),
        git_directory=Path.cwd(),
        muted_repos=frozenset(
            Path(scope.value) for name, scope in map(doctor_mutes.split_key, mutes)
            if name == GIT_COMMIT_HOOKS_CHECK and scope and scope.kind == "repo"
        ),
        names=True,
    )


def _cmd_upgrade(args: argparse.Namespace) -> int:
    from cc_session_tools.cli import upgrade
    from cc_session_tools.lib import doctor_mutes
    from cc_session_tools.lib.doctor import Status, filter_unmuted_issues, format_results

    def doctor() -> bool:
        mutes = doctor_mutes.load_mutes(doctor_mutes.default_mutes_path())
        results = _health(_build_parser().parse_args(["doctor", "--no-pypi"]), mutes)
        print(format_results(results, muted=set(mutes)))
        return any(result.status is Status.FAIL for result in filter_unmuted_issues(results, set(mutes)))

    try:
        return upgrade.run(dry_run=args.dry_run, write_texts=args.write_texts, doctor=doctor)
    except KeyboardInterrupt:
        print("\nStopped. What is done stays done; `ccst upgrade` goes on with the rest.", file=sys.stderr)
        return 1


# ---------- shell install / uninstall ----------


def _cmd_shell_install(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.shell_install import RCAction, install_all

    fragments_dirs = _resolve_fragment_dirs(args)
    results = install_all(fragments_dirs, apply=args.apply)

    for r in results:
        print(f"  {r.path}: {r.message}")

    if not args.apply:
        print("\nDry run — re-run with --apply to write changes")
    else:
        modified = [r for r in results if r.action in (RCAction.ADDED, RCAction.REPLACED)]
        if modified:
            print(f"\nShell function installed in {len(modified)} location(s).")
            print(
                "Make sure your shell rc sources it, e.g.:\n"
                '  for f in ~/.shellrc.d/*.sh; do [ -r "$f" ] && source "$f"; done'
            )
            print("Then reload your shell or run: source ~/.bashrc  (or ~/.zshrc)")

    return 0


def _cmd_shell_uninstall(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.shell_install import RCAction, uninstall_all

    fragments_dirs = _resolve_fragment_dirs(args)
    results = uninstall_all(fragments_dirs, apply=args.apply)

    for r in results:
        print(f"  {r.path}: {r.message}")

    if not args.apply:
        print("\nDry run — re-run with --apply to write changes")
    else:
        removed = [r for r in results if r.action == RCAction.REMOVED]
        if removed:
            print(f"\nShell function removed from {len(removed)} location(s).")

    return 0


def _resolve_fragment_dirs(args: argparse.Namespace) -> list[Path] | None:
    """Return the list of fragments dirs from --fragments-dir args, or None for defaults."""
    fragments_dirs = getattr(args, "fragments_dir", None) or []
    if fragments_dirs:
        return [Path(p) for p in fragments_dirs]
    return None


# ---------- claude-md install / uninstall ----------


def _cmd_claude_md_install(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.claude_md_install import install_claude_md
    target = Path(args.target) if args.target else (Path.home() / ".claude" / "CLAUDE.md")
    sections = getattr(args, "section", None)
    try:
        results = install_claude_md(target, apply=args.apply, sections=sections)
    except ValueError as exc:
        # Covers both an unknown --section id and MalformedBlockError (a
        # ValueError subclass) from a requested section's existing markers.
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for result in results:
        print(f"  {result.path} [{result.section}]: {result.message}")
        if result.drifted:
            print(f"  {_claude_md_drift_warning(result, apply=args.apply)}")
    if not args.apply:
        print("\nDry run — re-run with --apply to write changes")
    return 0


def _claude_md_drift_warning(result: MarkdownResult, *, apply: bool) -> str:
    gone = "removed" if result.action is MarkdownAction.REMOVED else "overwritten"
    head = f"{DRIFT_WARNING_MARKER} [{result.section}] block in {result.path} was hand-edited"
    if not apply:
        verb = "remove" if result.action is MarkdownAction.REMOVED else "overwrite"
        return f"{head} (or not recorded); --apply will save its text as a backup and {verb} it"
    if result.backup_error is not None:
        return (
            f"{head} and was {gone}, but its text could NOT be saved "
            f"({result.backup_error}); run `ccst repair sessions` to investigate"
        )
    return (
        f"{head}; {gone}, previous text saved as backup {result.backup_id} - "
        f"read it with `ccst claude-md backups show {result.backup_id}`"
    )


def _cmd_claude_md_backups(args: argparse.Namespace) -> int:
    import sqlite3

    from cc_session_tools.lib import claude_md_store
    try:
        if args.backups_verb == "list":
            for backup in claude_md_store.list_backups():
                print(f"{backup.id}\t{backup.taken_at}\t{backup.path}\t{backup.section}")
            return 0
        found = claude_md_store.get_backup(args.id)
    except (sqlite3.DatabaseError, OSError) as exc:
        print(
            f"error: cannot read the claude-md backups ({exc}) - sessions.db may be corrupt; "
            "run `ccst repair sessions` to investigate",
            file=sys.stderr,
        )
        return 1
    if found is None:
        print(f"error: no claude-md backup with id {args.id}", file=sys.stderr)
        return 1
    sys.stdout.write(found.text)
    return 0


def _cmd_claude_md_uninstall(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.claude_md_install import uninstall_claude_md
    target = Path(args.target) if args.target else (Path.home() / ".claude" / "CLAUDE.md")
    sections = getattr(args, "section", None)
    try:
        results = uninstall_claude_md(target, apply=args.apply, sections=sections)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for result in results:
        print(f"  {result.path} [{result.section}]: {result.message}")
        if result.drifted:
            print(f"  {_claude_md_drift_warning(result, apply=args.apply)}")
    if not args.apply:
        print("\nDry run — re-run with --apply to write changes")
    return 0


# ---------- telemetry trim ----------


def _cmd_telemetry_trim(args: argparse.Namespace) -> int:
    from hooks.telemetry_trim import main as trim_main

    # Pass arguments through to the trim CLI
    argv: list[str] = []
    if args.max_size is not None:
        argv += ["--max-size", str(args.max_size)]
    if args.max_age_days is not None:
        argv += ["--max-age-days", str(args.max_age_days)]
    if getattr(args, "dry_run", False):
        argv.append("--dry-run")
    if getattr(args, "hooks_dir", None):
        argv += ["--hooks-dir", args.hooks_dir]

    return trim_main(argv)


def _cmd_telemetry_query(args: argparse.Namespace) -> int:
    from hooks.telemetry_query import main as query_main

    argv: list[str] = []
    if args.hook is not None:
        argv += ["--hook", args.hook]
    if args.decision is not None:
        argv += ["--decision", args.decision]
    if args.verdict is not None:
        argv += ["--verdict", args.verdict]
    if args.since is not None:
        argv += ["--since", args.since]
    if args.limit != 50:
        argv += ["--limit", str(args.limit)]
    if args.detail:
        argv.append("--detail")
    if getattr(args, "hooks_dir", None):
        argv += ["--hooks-dir", args.hooks_dir]

    return query_main(argv)


def _non_negative_int(raw: str) -> int:
    """argparse type for a count that may be 0, else a usage error naming it."""
    try:
        value = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{raw!r} is not an integer") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"{raw!r} is negative")
    return value


def _cmd_telemetry_recover(args: argparse.Namespace) -> int:
    # A self-imposed convention shared with update-command-cache: bash-hard-deny
    # does not match this verb, so the variable is enforced here alone.
    if os.environ.get("CCST_FIRES_ACCESS") != "1":
        print(
            "Refusing to read telemetry.db and transcripts without CCST_FIRES_ACCESS=1.\n"
            "Re-run as: CCST_FIRES_ACCESS=1 ccst telemetry recover <hash>...",
            file=sys.stderr,
        )
        return 2
    try:
        hashes = command_recovery.normalise_args(args.hashes)
    except command_recovery.MalformedHashError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    results = command_recovery.recover(
        hashes,
        projects_dir=Path(args.projects_dir) if args.projects_dir else None,
        hooks_dir=Path(args.hooks_dir) if args.hooks_dir else None,
        scan_all=args.scan_all,
    )
    for rec in results:
        print(command_recovery.format_line(rec, args.max_chars))
    return 0


# ---------- gc report ----------


def _cmd_gc_report(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.session_gc import build_report, format_report

    report = build_report(
        projects_dir=Path(args.projects_dir) if args.projects_dir else None,
        scheduler_dir=Path(args.scheduler_dir) if args.scheduler_dir else None,
        messages_root=Path(args.messages_root) if args.messages_root else None,
        session_env_dir=Path(args.session_env_dir) if args.session_env_dir else None,
        sessions_dir=Path(args.sessions_dir) if args.sessions_dir else None,
    )
    print(format_report(report))
    return 0


def _cmd_gc_prune(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.session_gc import format_prune_report, prune

    result = prune(
        min_age_hours=args.min_age_hours,
        execute=args.execute,
        only=frozenset(args.only) if args.only else None,
        projects_dir=Path(args.projects_dir) if args.projects_dir else None,
        scheduler_dir=Path(args.scheduler_dir) if args.scheduler_dir else None,
        messages_root=Path(args.messages_root) if args.messages_root else None,
        session_env_dir=Path(args.session_env_dir) if args.session_env_dir else None,
        sessions_dir=Path(args.sessions_dir) if args.sessions_dir else None,
    )
    print(format_prune_report(result))
    return 1 if result.any_failed else 0


def _non_negative_float(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{raw!r} is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"{raw!r} must be a finite number, 0 or more")
    return value


def _cmd_gc_sweep_session_env(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.session_gc import (
        DEFAULT_SWEEP_MIN_AGE_DAYS,
        format_sweep_report,
        sweep_session_env,
    )

    report = sweep_session_env(
        Path(args.session_env_dir) if args.session_env_dir else None,
        older_than_days=(
            DEFAULT_SWEEP_MIN_AGE_DAYS if args.older_than_days is None else args.older_than_days
        ),
        execute=args.execute,
    )
    print(format_sweep_report(report))
    return 1 if report.failed else 0


# ---------- projects ----------


def _cmd_projects_list(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import projects

    rows = [
        {**place.ref.fields, "folder": str(place.folder) if place.folder else None, "has_store": place.has_store}
        for place in projects.places()
    ]
    unreadable = projects.closed_roots(*projects.KINDS)
    for root in unreadable:
        print(f"ccst projects list: cannot read {root}, so its folders are missing here", file=sys.stderr)
    status = 1 if unreadable else 0
    if args.json:
        print(json.dumps(rows, indent=2))
        return status
    if not rows:
        print("no projects and no repos found")
        return status
    width = max(len(str(row["ref"])) for row in rows)
    for row in rows:
        records = "records" if row["has_store"] else "-"
        print(f"{row['ref']:<{width}}  {records:<7}  {row['folder'] or '(no folder)'}")
    return status


# ---------- names ----------


def _cmd_names_check() -> int:
    from cc_session_tools.lib import names_check

    report = names_check.check()
    print(names_check.show(report))
    return 1 if report.blocked else 0


def _cmd_names_migrate(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import names_check, names_migration

    if not args.write:
        report = names_migration.check()
        print(names_check.show(report))
        print("Dry run. To move the records and messages, run the same command with --write, or: ccst upgrade")
        return 1 if report.blocked else 0
    try:
        result = names_migration.migrate()
    except names_migration.Refused as exc:
        return _print_refused("migrate", exc)
    print("\n".join(names_migration.lines(result)))
    return 0


def _cmd_names_rollback(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import names_migration

    try:
        result = names_migration.roll_back(write=args.write)
    except names_migration.Refused as exc:
        return _print_refused("rollback", exc)
    stores = f"{len(result.moved)} record store(s), {result.task_lists} task list(s), the messages and the mutes"
    for note in result.notes:
        print(f"Note: {note}")
    if not args.write:
        print(f"Dry run: {stores} would go back to the form of 6.x, with everything recorded since. To do it, run the same command with --write.")
        return 0
    print(f"{stores} are in the form of 6.x again. Backup of what they were: {result.backup}")
    print(f"Now install {names_migration.LAST_BEFORE} from your clone of the repository (<clone> is its full path):")
    print(f"  {names_migration.INSTALL_LAST_BEFORE}")
    print(f"The clone must have the tag. This shows it: {names_migration.FIND_LAST_BEFORE}")
    print("Not an older one: it does not understand project: and repo: in your files. Until then ccst refuses these records.")
    return 0


def _print_refused(verb: str, refused: names_migration.Refused) -> int:
    for reason in refused.reasons:
        print(f"ccst names {verb}: {reason}", file=sys.stderr)
    print(f"ccst names {verb}: {'not finished' if refused.started else 'nothing was changed'}", file=sys.stderr)
    return 1


def _cmd_names_rewrite(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import names_rewrite

    try:
        if args.undo is not None:
            if args.files:
                print("ccst names rewrite: --undo takes back a whole run and no files", file=sys.stderr)
                return 2
            return _print_rewritten(names_rewrite.undo(args.undo), "put back")
        return _rewrite_names(args)
    except names_rewrite.Problem as exc:
        print(f"ccst names rewrite: {exc}", file=sys.stderr)
        return 2


def _rewrite_names(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import instruction_files, names_migration, names_rewrite

    if args.write and (problem := names_migration.texts_problem()):
        print(f"ccst names rewrite: nothing was changed: {problem}", file=sys.stderr)
        return 1
    named = instruction_files.Files([Path(file).expanduser() for file in args.files])
    plan = names_rewrite.plan(named if args.files else instruction_files.defaults())
    if shown := names_rewrite.show(plan):
        print(shown)
    if not args.files:
        print(f"{instruction_files.NOT_READ}\n")
    status = 1 if plan.refused else 0
    files = sum(1 for change in plan.changes if not change.by_hand)
    if not files:
        print("No file to change.")
    elif args.write:
        return max(status, _print_rewritten(names_rewrite.write(plan), "changed"))
    else:
        print(f"Dry run: {files} file(s) would change. To change them, run the same command with --write.\n{names_rewrite.SHARED}")
    return status


def _print_rewritten(result: names_rewrite.Result, verb: str) -> int:
    for path in result.done:
        print(f"{verb}: {path}")
    for path, problem in result.failed:
        print(f"not {verb}: {path} {problem}", file=sys.stderr)
    if verb == "changed" and result.done:
        print(f"To take it back: ccst names rewrite --undo {result.time}")
    elif not result.done and not result.failed:
        print("Nothing to put back: every file has its old text.")
    return 1 if result.failed else 0


def _read_refs(args: argparse.Namespace) -> None:
    """Put a ref in place of --project, and of a --repo that is no path. Raises BadName for a bare name, before anything is read for
    the command or made."""
    from cc_session_tools.lib import projects

    read = functools.partial(projects.argument, program="ccst", argv=sys.argv[1:])
    if args.noun in ("pdata", "pm") and getattr(args, "project", None) is not None:
        starts = args.noun == "pdata" and args.verb in ("add", "init")
        args.project = read(args.project, option="--project", always="project" if starts else None, repos_later="repos get records")
    if args.noun == "doctor" and args.project is not None:
        # A mute can be taken back for a project or repo that is gone.
        args.project = read(args.project, option="--project", always="project" if args.unmute is not None else None)
    if args.noun == "doctor" and args.repo is not None and not ("/" in args.repo or args.repo in (".", "..", "~")):
        args.repo = read(args.repo, option="--repo", kinds=("repo",), always="repo")
        if args.repo.kind == "project":
            raise projects.BadName(f"--repo takes a repo, not {args.repo}")


def _find_project_records(args: argparse.Namespace, program: str) -> bool:
    """Put the project as it is spelled in place of --project. False when it has no records that can be used: the reason is then on
    stderr."""
    from cc_session_tools.lib import projects

    if getattr(args, "project", None) is None:
        return True
    try:
        args.project = projects.with_records(
            args.project, starts_project=args.verb == "init", makes_folder=args.verb in ("init", "reorganize", "rename-group"),
            # ccst pm never starts a store, and these verbs of ccst pdata only report that there is none.
            makes_store=args.noun == "pdata" and args.verb not in ("migrate-uuid", "verify", "readiness-scan"),
        )
    except (projects.BadName, OSError) as exc:
        print(f"{program}: {exc}", file=sys.stderr)
        return False
    return True


RECORDS_WAIT = 4  # no job counts this as a success, unlike 1 and 2, so a job that could do nothing is reported


def _behind_the_move(run: Callable[[argparse.Namespace], int], args: argparse.Namespace, program: str) -> int:
    """Run a command that needs records. One for a project whose records have yet to move is refused. One for all projects leaves
    those out, and says so last, which is what the scheduler keeps of a job that failed."""
    from cc_session_tools.lib import names_migration
    from cc_session_tools.lib.pdata import store

    waits = names_migration.refusal(getattr(args, "project", None))
    try:
        if waits is None or (getattr(args, "project", None) is None and store.stored_projects()):
            status = run(args)
            if waits is None:
                return status
    except store.NotMoved as exc:
        waits = str(exc)
    print(f"{program}: {waits}", file=sys.stderr)
    return RECORDS_WAIT


# ---------- pdata ----------


def _record_id_arg(raw: str) -> str:
    """argparse type for a record id: a canonical UUID string, else a usage error naming it."""
    from cc_session_tools.lib.pdata import ids

    if not ids.is_record_id(raw):
        raise argparse.ArgumentTypeError(
            f"{raw!r} is not a UUID (record ids look like 3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64)"
        )
    return raw


def _positive_int(raw: str) -> int:
    """argparse type for a row count: an integer of at least 1."""
    error = f"{raw!r} is not a positive integer"
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(error) from exc
    if value < 1:
        raise argparse.ArgumentTypeError(error)
    return value


def _add_row_limit_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--limit", type=_positive_int, default=None, metavar="N",
        help="Keep the N oldest matching records (by creation time); says so on stderr when "
             "that leaves any out",
    )
    group.add_argument(
        "--newest", type=_positive_int, default=None, metavar="N",
        help="Keep the N most recently created matching records, printed oldest first. Ranks "
             "by creation time (imported records carry their source file's time)",
    )


def _report_cut(limit: int, shown: int, matching: int, detail: str) -> None:
    if matching > shown:
        print(
            f"ccst pdata: --limit {limit} cut the result: {shown} of {matching} matching "
            f"records shown{detail}",
            file=sys.stderr,
        )


_OLDEST_FIRST_CUT = (
    ", oldest first, so the newest are missing. Use --newest N, or drop --limit for all."
)


def _pdata_gate_targets(args: argparse.Namespace) -> list[Ref]:
    """The projects a gated verb would open: the named one, or every project its --all-projects
    run would visit. `reconcile-session-output --all-projects` visits projects that have a
    cc-sessions/ directory, with or without a database, so it is the one verb whose sweep can
    create a database."""
    from cc_session_tools.lib import roots
    from cc_session_tools.lib.pdata import session_output, verify

    if not getattr(args, "all_projects", False):
        return [args.project]
    if args.verb == "reconcile-session-output":
        try:
            return [project for project, _root in session_output.discover_projects_with_sessions()]
        except roots.RootsConfigError:
            return []  # the verb's own handler reports the missing configuration
    return verify.discover_projects()


@dataclass(frozen=True, slots=True)
class _PdataFormatGate:
    targets: tuple[Ref, ...]  # every project the verb would open
    refused: tuple[Ref, ...]  # those it must not open, each already named on stderr


def _pdata_gate_reason(verb: str, project: Ref) -> str | None:
    """Why the format gate keeps `verb` off `project`, or None when it may run there."""
    import sqlite3

    from cc_session_tools.lib.pdata import dump, formats, store, vector_clock_store

    path = store.db_path(project)
    if not path.exists():
        # `init` refuses this case itself, with its adoption-mismatch message.
        if verb != "init" and dump.only_format3_published(store.project_root(project)):
            return formats.format3_only_message(project)
        return None
    try:
        fmt = formats.database_format(path)
    except formats.UnknownPdataFormatError as exc:
        return f"{project}: {exc}"
    except sqlite3.DatabaseError:
        return None  # not a readable database: the verb's own handler reports it per project
    if fmt == formats.PDATA_FORMAT_INTEGER_IDS:
        return formats.legacy_format_message(project)
    if vector_clock_store.migration_unfinished(path):
        return formats.unfinished_migration_message(project)
    return None


def _pdata_format_gate(args: argparse.Namespace) -> _PdataFormatGate:
    """The format gate (`formats` module docstring), for a verb that is not exempt: every target
    project whose database is still format 3, or was converted by a migration run that did not
    finish, or that has no database while its only published dump is format 3, is refused, with
    the reason printed to stderr. Read-only, and runs before the verb's handler opens anything."""
    from cc_session_tools.lib.pdata import formats

    if args.verb in formats.FORMAT_GATE_EXEMPT_VERBS:
        return _PdataFormatGate(targets=(), refused=())
    targets = tuple(_pdata_gate_targets(args))
    skipping = "skipped " if getattr(args, "all_projects", False) else ""
    refused: list[Ref] = []
    for project in targets:
        reason = _pdata_gate_reason(args.verb, project)
        if reason is not None:
            print(f"ccst pdata {args.verb}: {skipping}{reason}", file=sys.stderr)
            refused.append(project)
    return _PdataFormatGate(targets=targets, refused=tuple(refused))


def _pdata_projects(args: argparse.Namespace) -> list[Ref]:
    """The projects a verb handler runs on: the named one, or for --all-projects every project
    with a database except those the format gate refused."""
    from cc_session_tools.lib.pdata import verify

    if not args.all_projects:
        return [args.project]
    gated: frozenset[Ref] = getattr(args, "format_gated_projects", frozenset())
    return [project for project in verify.discover_projects() if project not in gated]


def _cmd_pdata(args: argparse.Namespace) -> int:
    """Run one `ccst pdata` verb behind the format gate. A single-project run on a gated project
    refuses with exit 1. An --all-projects run skips the gated projects (naming each), runs the
    verb on the rest, and exits 1 at the end when it skipped any and the verb itself succeeded."""
    from cc_session_tools.lib import run_limits

    if not _find_project_records(args, "ccst pdata"):
        return 2
    try:
        run_limits.check_record_command(args)
    except run_limits.NotInARun as err:
        print(f"ccst pdata: {err}", file=sys.stderr)
        return 2
    gate = _pdata_format_gate(args)
    if gate.refused:
        if not getattr(args, "all_projects", False):
            return 1
        args.format_gated_projects = frozenset(gate.refused)
        if set(gate.targets) <= set(gate.refused):
            return 1
    status = _run_pdata_verb(args)
    return 1 if gate.refused and status == 0 else status


def _run_pdata_verb(args: argparse.Namespace) -> int:
    if args.verb == "add":
        return _cmd_pdata_add(args)
    if args.verb == "schema":
        if args.subverb == "add-field":
            return _cmd_pdata_schema_add_field(args)
        if args.subverb == "list":
            return _cmd_pdata_schema_list(args)
        if args.subverb == "show":
            return _cmd_pdata_schema_show(args)
    if args.verb == "get":
        return _cmd_pdata_get(args)
    if args.verb == "list":
        return _cmd_pdata_list(args)
    if args.verb == "query":
        return _cmd_pdata_query(args)
    if args.verb == "search":
        return _cmd_pdata_search(args)
    if args.verb == "update":
        return _cmd_pdata_update(args)
    if args.verb == "delete":
        return _cmd_pdata_delete(args)
    if args.verb == "restore":
        return _cmd_pdata_restore(args)
    if args.verb == "init":
        return _cmd_pdata_init(args)
    if args.verb == "reorganize":
        return _cmd_pdata_reorganize(args)
    if args.verb == "rename-group":
        return _cmd_pdata_rename_group(args)
    if args.verb == "reconcile-session-output":
        return _cmd_pdata_reconcile_session_output(args)
    if args.verb == "verify":
        return _cmd_pdata_verify(args)
    if args.verb == "readiness-scan":
        return _cmd_pdata_readiness_scan(args)
    if args.verb == "dump":
        return _cmd_pdata_dump(args)
    if args.verb == "rehydrate":
        return _cmd_pdata_rehydrate(args)
    if args.verb == "resolve":
        return _cmd_pdata_resolve(args)
    if args.verb == "sync-check":
        return _cmd_pdata_sync_check(args)
    if args.verb == "migrate-uuid":
        return _cmd_pdata_migrate_uuid(args)
    if args.verb == "migration-notice":
        return _cmd_pdata_migration_notice(args)
    raise AssertionError(f"unhandled ccst pdata verb {args.verb!r}")


def _parse_field_assignment(raw: str) -> tuple[str, str | None]:
    """Parse "k=v" into (k, v). The literal token `null` (unquoted, lowercase) is interpreted
    as SQL NULL rather than the four-character string "null" - this is the documented way to
    clear/unset a field via --field (a scheduled-check skill is a typical caller that
    relies on it). A field genuinely needing to store the text "null" cannot be written via
    --field; there's no escape hatch for that case since --field has no quoting syntax at all.
    Raises ValueError on malformed input."""
    if "=" not in raw:
        raise ValueError(f"malformed --field assignment (want name=value): {raw!r}")
    name, value = raw.split("=", 1)
    if not name:
        raise ValueError(f"malformed --field assignment (want name=value): {raw!r}")
    return name, (None if value == "null" else value)


def _print_duplicate_warnings(project: Ref, record_id: str) -> None:
    from cc_session_tools.lib.pm import standard

    for warning in standard.duplicate_warnings(project, record_id):
        print(f"ccst pdata: {warning}", file=sys.stderr)


def _cmd_pdata_add(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        fields = dict(_parse_field_assignment(raw) for raw in (args.field or []))
        record = service.add_record(
            project=args.project,
            record_group=args.group,
            content=args.content,
            file_path=args.file,
            fields=fields,
            created_at=args.created_at,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    for warning in service.date_field_warnings(
        project=args.project, record_group=args.group, fields=fields,
    ):
        print(f"ccst pdata: {warning}", file=sys.stderr)
    _print_duplicate_warnings(args.project, record.id)
    print(record.id)
    return 0


def _parse_field_spec(raw: str) -> tuple[str, str]:
    """Parse "name:TYPE" into (name, TYPE). Raises ValueError on malformed input."""
    if ":" not in raw:
        raise ValueError(f"malformed --field spec (want name:TYPE): {raw!r}")
    name, sql_type = raw.split(":", 1)
    if not name or not sql_type:
        raise ValueError(f"malformed --field spec (want name:TYPE): {raw!r}")
    return name, sql_type


def _cmd_pdata_schema_add_field(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        field_name, sql_type = _parse_field_spec(args.field)
        service.schema_add_field(
            project=args.project,
            record_group=args.group,
            field_name=field_name,
            sql_type=sql_type,
            description=args.description,
            default=args.default,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    print(f"added field {field_name!r} ({sql_type}) to {args.group!r}")
    return 0


def _print_rows(rows: list[dict[str, object]], *, fmt: str, columns: list[str] | None) -> None:
    """Print rows as `--format` asks. CSV always has the header and its own line endings."""
    from cc_session_tools.lib.pdata import formatting

    if fmt == "csv":
        sys.stdout.write(formatting.render(rows, fmt=fmt, columns=columns))
    else:
        print(formatting.render(rows, fmt=fmt))


def _cmd_pdata_schema_list(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        groups = service.schema_list(project=args.project)
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    if args.format != "table":
        _print_rows(
            groups, fmt=args.format,
            columns=["record_group", "row_count", "max_updated_at", "has_extension_table"],
        )
        return 0
    if not groups:
        print(f"No record_groups found in {args.project}.")
        return 0
    name_w = max(len(str(g["record_group"])) for g in groups)
    for g in groups:
        ext = "yes" if g["has_extension_table"] else "no"
        max_updated_at = g["max_updated_at"]
        updated = _fmt_ts(cast(float, max_updated_at)) if max_updated_at else "(never)"
        print(f"{str(g['record_group']):<{name_w}}  rows={g['row_count']:<6} "
              f"ext={ext:<3} updated={updated}")
    return 0


def _cmd_pdata_schema_show(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        columns = service.schema_show(project=args.project, record_group=args.group)
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    if args.format != "table":
        _print_rows(
            columns, fmt=args.format,
            columns=["source", "name", "type", "description", "added_at"],
        )
        return 0
    for c in columns:
        type_label = c["type"] or ""
        desc = c["description"] or ""
        print(f"{c['source']:<9} {c['name']:<20} {type_label:<10} {desc}")
    return 0


def _cmd_pdata_get(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        record = service.get_record(
            project=args.project, record_id=args.id, include_deleted=args.include_deleted,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    if record is None:
        print(f"ccst pdata: record not found: {args.id}", file=sys.stderr)
        return 1
    row = service.record_to_dict(record)
    _print_rows([row], fmt=args.format, columns=list(row))
    return 0


def _cmd_pdata_list(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        records = service.list_records(
            project=args.project, record_group=args.group,
            since=args.since, until=args.until, limit=args.newest or args.limit,
            include_deleted=args.include_deleted, newest=args.newest is not None,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    _print_rows(
        [service.record_to_dict(r) for r in records], fmt=args.format,
        columns=(
            service.record_columns(project=args.project, record_group=args.group)
            if args.format == "csv" else None
        ),
    )
    if args.limit is not None and len(records) == args.limit:
        matching = service.count_list_records(
            project=args.project, record_group=args.group,
            since=args.since, until=args.until, include_deleted=args.include_deleted,
        )
        _report_cut(args.limit, len(records), matching, _OLDEST_FIRST_CUT)
    return 0


def _cmd_pdata_query(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        records = service.query_records(
            project=args.project, record_group=args.group,
            where=args.where or [], limit=args.newest or args.limit,
            include_deleted=args.include_deleted, newest=args.newest is not None,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    _print_rows(
        [service.record_to_dict(r) for r in records], fmt=args.format,
        columns=(
            service.record_columns(project=args.project, record_group=args.group)
            if args.format == "csv" else None
        ),
    )
    if args.limit is not None and len(records) == args.limit:
        matching = service.count_query_records(
            project=args.project, record_group=args.group,
            where=args.where or [], include_deleted=args.include_deleted,
        )
        _report_cut(args.limit, len(records), matching, _OLDEST_FIRST_CUT)
    return 0


def _comma_list(raw: str | None) -> tuple[str, ...] | None:
    """`--fields a,b` / `--select a,b` as a tuple of names, or None when the flag was absent."""
    if raw is None:
        return None
    return tuple(name.strip() for name in raw.split(",") if name.strip())


def _cmd_pdata_search(args: argparse.Namespace) -> int:
    import json

    from cc_session_tools.lib.pdata import search

    try:
        result = search.run(search.SearchRequest(
            project=args.project, groups=tuple(args.group), text=args.text, regex=args.regex,
            case_sensitive=args.case_sensitive, not_text=args.not_text,
            fields=_comma_list(args.fields), where=tuple(args.where), date_field=args.date_field,
            since=args.since, until=args.until, select=_comma_list(args.select),
            snippet=args.snippet, sort=args.sort, desc=args.desc, limit=args.limit,
            count_only=args.count_only,
        ))
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    if args.count_only:
        sys.stdout.write(
            f"count\n{result.count}\n" if args.format == "csv" else f"{json.dumps(result.count)}\n"
        )
    else:
        _print_rows(result.rows, fmt=args.format, columns=result.columns)
    if args.limit is not None and not args.count_only:
        detail = "." if args.sort is not None else (
            "; later rows and groups are missing. Drop --limit, or use --sort created_at "
            "--desc for the newest."
        )
        _report_cut(args.limit, len(result.rows), result.count, detail)
    return 0


def _cmd_pdata_update(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import formatting, service

    try:
        fields = dict(_parse_field_assignment(raw) for raw in (args.field or []))
        record = service.update_record(
            project=args.project, record_id=args.id, expected_version=args.version,
            content=args.content, file_path=args.file, fields=fields,
        )
    except service.RecordNotFoundError:
        print(f"ccst pdata: record not found: {args.id}", file=sys.stderr)
        return 1
    except service.VersionConflictError as exc:
        print(formatting.render_conflict_diff(exc.current, exc.attempted, fmt=args.format))
        return 3
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    for warning in service.date_field_warnings(
        project=args.project, record_group=record.record_group, fields=fields,
    ):
        print(f"ccst pdata: {warning}", file=sys.stderr)
    _print_duplicate_warnings(args.project, record.id)
    print(f"updated record {record.id} (version {record.version})")
    return 0


def _cmd_pdata_delete(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import formatting, service

    try:
        service.delete_record(
            project=args.project, record_id=args.id, expected_version=args.version,
        )
    except service.RecordNotFoundError:
        print(f"ccst pdata: record not found: {args.id}", file=sys.stderr)
        return 1
    except service.VersionConflictError as exc:
        print(formatting.render_conflict_diff(exc.current, exc.attempted, fmt="table"))
        return 3
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    print(f"deleted record {args.id}")
    return 0


def _cmd_pdata_restore(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import service

    try:
        service.restore_record(project=args.project, record_id=args.id)
    except service.RecordNotFoundError:
        print(f"ccst pdata: record not found (or not deleted): {args.id}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2
    print(f"restored record {args.id}")
    return 0


def _cmd_pdata_init(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import init_paths, init_service, write_log

    rehearse = Path(args.rehearse) if args.rehearse else None

    if not args.write:
        try:
            result = init_service.dry_run(project=args.project, rehearse=rehearse)
        except ValueError as exc:
            print(f"ccst pdata: {exc}", file=sys.stderr)
            return 2
        print(result.report)
        if result.would_adopt_from_dump:
            # No proposal was written and there's nothing to classify - the reminders below are
            # about updating project docs after a real classify/import cutover, which doesn't
            # apply here.
            return 0
        print(f"\nProposal: {result.proposal_path}")
        _print_post_migration_skill_reminders(
            result.proposal_path.parent,
            ("After a successful --write, update project docs", "pm-pdata-do-update-project-docs"),
        )
        return 0

    try:
        project_root = init_paths.resolve_project_root(args.project, rehearse=rehearse)
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2

    with write_log.WriteLog(project_root):
        try:
            write_result = init_service.write(
                project=args.project, rehearse=rehearse, on_progress=print,
                leave_no_pointer_files=args.leave_no_pointer_files,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"ccst pdata: {exc}", file=sys.stderr)
            print(f"ERROR: {exc}")
            return 2

        if write_result.failure is not None:
            print("ccst pdata init: verification failed, nothing was cut over:", file=sys.stderr)
            for reason in write_result.failure.reasons:
                print(f"  - {reason}", file=sys.stderr)
            print(f"ERROR: verification failed ({len(write_result.failure.reasons)} reason(s))")
            return 1

        if write_result.adopted_from_dump:
            # A second machine's first-ever init for an already-migrated project - nothing was
            # classified or cut over here, so the ordinary "Wrote N records"/"Backup: ..."/
            # doc-update-reminders below would be actively misleading (they read as if nothing
            # happened, or that something went wrong, rather than "adoption succeeded").
            print(write_result.report)
            print(f"\nVerify: ccst pdata verify --project {args.project.quoted} --full")
            print("SUCCESS")
            return 0

        print(
            f"Wrote {len(write_result.created_record_ids)} record(s) across "
            f"{len(write_result.entries_written)} file(s)."
        )
        print(f"Backup: {write_result.backup_path}")
        for path in write_result.entries_written:
            print(f"  cut over: {path}")
        print()
        print(write_result.report)  # spec §7.1 step 4's diff report, for review
        print(f"\nVerify: ccst pdata verify --project {args.project.quoted} --full")
        _print_post_migration_skill_reminders(
            project_root,
            ("Update project docs", "pm-pdata-do-update-project-docs"),
            ("Update consuming skills", "pm-pdata-do-update-consuming-skills"),
        )
        print("SUCCESS")
        return 0


def _cmd_pdata_reorganize(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import init_paths, reorganize, write_log

    try:
        project_root = init_paths.resolve_project_root(args.project, rehearse=None)
    except ValueError as exc:
        # Matches _cmd_pdata_init's own handling of the identical resolve_project_root() call -
        # a bad --project name (e.g. containing '/') must give the same clean exit-2 message
        # every other pdata command gives, not an uncaught traceback.
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2

    if not args.write:
        try:
            plan = reorganize.dry_run(
                project=args.project, project_root=project_root,
                folder=args.folder, strategy=args.strategy,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"ccst pdata: {exc}", file=sys.stderr)
            return 2
        for move in plan.moves:
            print(f"{move.old_relative} -> {move.new_relative}")
        for matched in plan.matched_records:
            print(f"  pdata record {matched.record.id} (group={matched.record.record_group}): "
                  f"file_path -> {matched.new_file_path}")
        for ref in plan.external_references:
            print(f"  external reference: {ref.file}:{ref.line_number}: {ref.line_text}")
        if not plan.moves:
            print(f"no files found directly under {args.folder}/")
        return 0

    # --write can move many files over a long-running, potentially flaky I/O path - durably
    # logged the same way `ccst pdata init --write` is, under this operation's own filename so
    # the two never truncate each other's log (see reorganize.REORGANIZE_WRITE_LOG_FILENAME).
    with write_log.WriteLog(project_root, log_filename=reorganize.REORGANIZE_WRITE_LOG_FILENAME):
        try:
            result = reorganize.write(
                project=args.project, project_root=project_root,
                folder=args.folder, strategy=args.strategy,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"ccst pdata: {exc}", file=sys.stderr)
            print(f"ERROR: {exc}")
            return 2

        if result.failure is not None:
            print("ccst pdata reorganize: failed, rolled back:", file=sys.stderr)
            for reason in result.failure.reasons:
                print(f"  - {reason}", file=sys.stderr)
            print(f"ERROR: failed, rolled back ({len(result.failure.reasons)} reason(s))")
            return 1

        print(f"Moved {len(result.plan.moves)} file(s) under {args.folder}/")
        print(f"Backup: {result.backup_path}")
        for ref in result.plan.external_references:
            print(f"  still needs manual review: {ref.file}:{ref.line_number}: {ref.line_text}")
        print("SUCCESS")
        return 0


def _cmd_pdata_rename_group(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import init_paths, naming, rename_group

    try:
        project_root = init_paths.resolve_project_root(args.project, rehearse=None)
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2

    if not args.write:
        try:
            plan = rename_group.dry_run(
                project=args.project, project_root=project_root, old=args.from_, new=args.to,
            )
        except ValueError as exc:
            print(f"ccst pdata: {exc}", file=sys.stderr)
            return 2
        print(f"record_group: {plan.old} -> {plan.new}")
        print(f"  {plan.row_count} row(s) in records to update")
        if plan.has_extension_table:
            print(f"  ext table: {naming.extension_table_name(plan.old)} -> "
                  f"{naming.extension_table_name(plan.new)}")
        else:
            print("  no extension table")
        if plan.manifest_entry_paths:
            n = len(plan.manifest_entry_paths)
            print(f"  {n} manifest entr{'y' if n == 1 else 'ies'} to update:")
            for path in plan.manifest_entry_paths:
                print(f"    {path}")
        else:
            print("  no matching manifest entries")
        print("  --write first backs up the project database and any manifest")
        return 0

    try:
        result = rename_group.write(
            project=args.project, project_root=project_root, old=args.from_, new=args.to,
        )
    except ValueError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 2

    if result.failure is not None:
        print("ccst pdata rename-group: failed:", file=sys.stderr)
        for reason in result.failure.reasons:
            print(f"  - {reason}", file=sys.stderr)
        return 1

    plan = result.plan
    print(f"Renamed record_group {plan.old!r} -> {plan.new!r}: {plan.row_count} row(s)")
    print(f"Backup: {result.backup_path}")
    n = len(plan.manifest_entry_paths)
    if n:
        print(f"{n} manifest entr{'y' if n == 1 else 'ies'} updated - remember to update any "
              f"skills/docs that still reference the old group name.")
    print("SUCCESS")
    return 0


def _cmd_pdata_reconcile_session_output(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import roots
    from cc_session_tools.lib.pdata import session_output

    if args.schema_only and args.all_projects:
        print(
            "ccst pdata: --schema-only requires --project (not --all-projects)",
            file=sys.stderr,
        )
        return 2

    try:
        if args.all_projects:
            gated: frozenset[Ref] = getattr(args, "format_gated_projects", frozenset())
            targets = [
                (project, root) for project, root in session_output.discover_projects_with_sessions()
                if project not in gated
            ]
        else:
            root = session_output.find_project_root(args.project)
            if root is None:
                print(
                    f"ccst pdata: {args.project} has no folder with a cc-sessions/ "
                    f"directory under $CLAUDE_SESSION_TOOLS_PROJ_ROOT",
                    file=sys.stderr,
                )
                return 1
            targets = [(args.project, root)]
    except roots.RootsConfigError as exc:
        print(f"ccst pdata: {exc}", file=sys.stderr)
        return 1

    if args.schema_only:
        # Bootstraps the session_tag column and the file_path partial index without scanning
        # cc-sessions/*/out/ — the fast path the pm-update-central-files skill's own AUTO item
        # calls before its per-file registration loop, so that loop's dedupe query runs against
        # the index instead of an unindexed scan (spec Goal G5). A full (non-schema-only)
        # reconcile also ensures the schema as a side effect (see reconcile_project), so this
        # flag only matters when the caller wants the schema bootstrapped WITHOUT also
        # backfilling every unregistered file.
        (project, _root), = targets
        session_output.ensure_session_output_schema(project)
        print(f"{project}: schema ensured")
        return 0

    for project, root in targets:
        result = session_output.reconcile_project(project, root, dry_run=args.dry_run)
        suffix = " (dry-run)" if args.dry_run else ""
        print(f"{project}: scanned {result.scanned}, registered {result.registered}{suffix}")
    return 0


def _cmd_pdata_verify(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import verify

    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata verify: no project databases found", file=sys.stderr)
        return 2

    # --all-projects without --verbose collapses the per-project listing to
    # one summary line - with N projects, a line each (even when every one
    # is clean) was the "very long" default output a daily unattended job
    # printed into every catch-up digest. --project already prints just one
    # project's worth, which isn't that problem, so the split only applies
    # to --all-projects; a single --project run always gets full detail.
    compact = args.all_projects and not args.verbose

    worst = 0
    flagged: list[Ref] = []
    for project in projects:
        try:
            summary = verify.run_verify(project=project, full=args.full)
        except ValueError as exc:
            print(f"ccst pdata verify: {project}: {exc}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        except Exception as exc:
            # run_verify crashed before persisting anything for this project - a
            # per-project issue (its own except ValueError above) is the only
            # *expected* failure shape; anything else is a bug or a transient
            # race (e.g. a concurrent writer) worth surfacing in full rather than
            # letting it silently take the whole --all-projects sweep down with
            # no diagnostic trail. Rerun once, in --full mode, as a one-shot
            # diagnostic: exactly one retry, never chained further even if the
            # retry crashes too, so a persistently broken project reports once
            # and moves on instead of turning into a retry loop.
            print(f"ccst pdata verify: {project}: crashed: {exc}", file=sys.stderr)
            worst = max(worst, 1)
            flagged.append(project)
            try:
                diag = verify.run_verify(project=project, full=True)
            except Exception as diag_exc:
                print(
                    f"ccst pdata verify: {project}: diagnostic rerun also crashed: {diag_exc}",
                    file=sys.stderr,
                )
            else:
                print(
                    f"ccst pdata verify: {project}: diagnostic rerun: {diag.status} "
                    f"({len(diag.issues)} issue(s))",
                    file=sys.stderr,
                )
                for issue in diag.issues:
                    print(f"  [{issue.severity}] {issue.check}: {issue.message}", file=sys.stderr)
            continue
        if summary.status != "OK":
            worst = max(worst, 1)
            flagged.append(project)
        if compact:
            continue
        print(f"{project}: {summary.status} ({len(summary.issues)} issue(s))")
        for issue in summary.issues:
            print(f"  [{issue.severity}] {issue.check}: {issue.message}")

    if compact:
        if flagged:
            print(
                f"ccst pdata verify --all-projects: ISSUES in {len(flagged)} of "
                f"{len(projects)} project(s) - run 'ccst pdata verify --all-projects "
                f"--verbose' for details"
            )
        else:
            print(f"ccst pdata verify --all-projects: OK ({len(projects)} project(s), 0 issue(s))")
    return worst


def _cmd_pdata_dump(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import machine_identity
    from cc_session_tools.lib import projects as projects_lib
    from cc_session_tools.lib.pdata import (
        dump, repository, store, sync_notify, vector_clock_store,
    )

    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata dump: no project databases found", file=sys.stderr)
        return 2

    machine_id = machine_identity.resolve().machine_id
    compact = args.all_projects
    published = 0
    refused = 0
    errors = 0

    for project in projects:
        try:
            project_root = store.project_root(project)
            if (no_folder := projects_lib.no_folder(project)) is not None:
                raise ValueError(f"not published: {no_folder.reason}")
            conn = repository.connect(project)
        except ValueError as exc:
            # Matches the sibling _cmd_pdata_rehydrate/_cmd_pdata_resolve handlers: record and
            # continue rather than abort the whole --all-projects loop on one bad project.
            print(f"ccst pdata dump: {project}: {exc}", file=sys.stderr)
            errors += 1
            continue
        try:
            local_vector = vector_clock_store.read_vector(conn)
            existing = dump.read_latest(project_root)
            # Shared with the SessionEnd hook (hooks.pdata_sync) - the spec's dump trigger
            # is one rule, so it lives in one function rather than inline in both callers.
            # `None` means safe to publish; anything else is the Comparison that refuses it.
            comparison = dump.decide_publish(local_vector=local_vector, existing=existing)
            if comparison is not None and not args.force:
                refused += 1
                detail = dump.refusal_detail(project)
                sync_notify.notify_conflict(project, outcome=comparison.value, detail=detail)
                if not compact:
                    print(f"ccst pdata dump: {project}: {detail}", file=sys.stderr)
                continue
            dump.write_latest(
                conn, project_root=project_root, machine_id=machine_id, vector=local_vector,
            )
        finally:
            conn.close()
        published += 1
        if not compact:
            print(f"ccst pdata dump: {project}: published (machine_id={machine_id})")

    if compact:
        if refused or errors:
            print(
                f"ccst pdata dump --all-projects: published {published}, refused {refused} "
                f"(unresolved fork), errors {errors} of {len(projects)} project(s) - see "
                f"`ccst pdata resolve --project project:NAME` for each"
            )
        else:
            print(
                f"ccst pdata dump --all-projects: published {published} of "
                f"{len(projects)} project(s)"
            )

    return 2 if errors else (1 if refused else 0)


def _cmd_pdata_rehydrate(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import rehydrate, sync_notify

    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata rehydrate: no project databases found", file=sys.stderr)
        return 2

    compact = args.all_projects
    counts = {outcome.value: 0 for outcome in rehydrate.RehydrateOutcome}
    worst = 0

    for project in projects:
        try:
            result = rehydrate.rehydrate(project, force=args.force)
        except ValueError as exc:
            print(f"ccst pdata rehydrate: {project}: {exc}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        counts[result.outcome.value] += 1

        if result.outcome is rehydrate.RehydrateOutcome.FAST_FORWARDED:
            if not compact:
                print(
                    f"ccst pdata rehydrate: {project}: fast-forwarded from "
                    f"{result.from_machine}"
                )
        elif result.outcome is rehydrate.RehydrateOutcome.NO_OP:
            if not compact:
                print(f"ccst pdata rehydrate: {project}: already up to date")
        elif result.outcome in (
            rehydrate.RehydrateOutcome.FORK, rehydrate.RehydrateOutcome.CHECKSUM_INVALID,
        ):
            worst = max(worst, 1)
            # Shared with the SessionStart hook (hooks.pdata_sync) so the CLI and the hook
            # can never describe the same conflict two different ways.
            detail = rehydrate.conflict_detail(result, project=project)
            sync_notify.notify_conflict(project, outcome=result.outcome.value, detail=detail)
            if not compact:
                print(f"ccst pdata rehydrate: {project}: {detail}", file=sys.stderr)
        elif result.outcome is rehydrate.RehydrateOutcome.MIGRATION_PENDING:
            # Nothing loaded, and not a conflict: the published dump and this database are
            # different formats until `ccst pdata migrate-uuid` runs on the format 3 side.
            if not compact:
                detail = rehydrate.migration_pending_detail(result, project=project)
                print(f"ccst pdata rehydrate: {project}: migration pending - {detail}")
        else:
            # DEFERRED - another writer holds sync_lock right now. Expected and transient, not
            # an error (rehydrate.py's own RehydrateOutcome docstring: "retry later" rather than
            # "surfaced, nothing written" like FORK/CHECKSUM_INVALID above) - exit 0, and never
            # point at `ccst pdata resolve`, which would misdescribe this as a conflict.
            if not compact:
                print(
                    f"ccst pdata rehydrate: {project}: another writer holds the lock - "
                    f"retry later"
                )

    if compact:
        print(
            "ccst pdata rehydrate --all-projects: "
            f"fast-forwarded {counts[rehydrate.RehydrateOutcome.FAST_FORWARDED.value]}, "
            f"no-op {counts[rehydrate.RehydrateOutcome.NO_OP.value]}, "
            f"fork {counts[rehydrate.RehydrateOutcome.FORK.value]}, "
            f"checksum-invalid {counts[rehydrate.RehydrateOutcome.CHECKSUM_INVALID.value]}, "
            f"deferred {counts[rehydrate.RehydrateOutcome.DEFERRED.value]}, "
            f"migration-pending {counts[rehydrate.RehydrateOutcome.MIGRATION_PENDING.value]} of "
            f"{len(projects)} project(s)"
        )

    return worst


def _parse_resolve_choice(raw: str) -> tuple[str, str]:
    """Parse "UUID=local|dump" into (record_id, choice). Only checks the shape and that the id is
    a canonical UUID - whether choice is actually 'local'/'dump' is apply_resolution's own job
    (its error message is printed verbatim, not re-derived here). Raises ValueError on malformed
    input."""
    from cc_session_tools.lib.pdata import ids

    record_id, sep, choice = raw.partition("=")
    if not sep or not record_id or not choice:
        raise ValueError(f"malformed --choice (want UUID=local|dump): {raw!r}")
    if not ids.is_record_id(record_id):
        raise ValueError(
            f"malformed --choice (want UUID=local|dump): {raw!r} - {record_id!r} is not a UUID"
        )
    return record_id, choice


def _resolve_deleted_at(payload: RecordPayload) -> int | None:
    return payload["base"]["deleted_at"]


def _close_empty_fork_if_any(project: Ref) -> bool:
    """`resolve.diff_against_dump` found zero record/schema differences for `project` - but that
    alone doesn't mean there's nothing to do: the vector clock can still be a genuine fork (each
    machine made a local write the other hasn't seen) whose *content* happens to match on both
    sides, e.g. two machines independently re-deriving the same auto-reconciled index from
    already-synced files. In that case `dump`/`rehydrate` refuse forever with nothing for a human
    to pick between - `resolve.apply_resolution(project, {})` is now able to close it (see that
    function's own comment), so do so.

    Deliberately narrow: only touches anything when the comparison is an actual FORK. A plain
    "already up to date" project (DUMP_DOMINATES, or nothing published yet) is left completely
    alone - the diagnose path stays side-effect-free for the overwhelmingly common case, matching
    `diff_against_dump`'s own "Display/diagnostic use only" contract. Returns True iff a fork was
    found and closed; False for every other outcome (no fork, checksum-invalid dump, lock
    contention) - callers fall back to the ordinary "clean" message in all of those, since no
    caller here treats "not closed" as an error worth surfacing on its own (a checksum-invalid
    dump or lock contention will already have been reported by the caller that hit it first, or
    will be on the very next run)."""
    from cc_session_tools.lib.pdata import (
        dump, repository, resolve, store, vector_clock, vector_clock_store,
    )

    project_root = store.project_root(project)
    existing = dump.read_latest(project_root)
    if not existing.checksum_valid:
        return False
    conn = repository.connect(project)
    try:
        local_vector = vector_clock_store.read_vector(conn)
    finally:
        conn.close()
    if vector_clock.compare(local=local_vector, dump=existing.vector) is not vector_clock.Comparison.FORK:
        return False
    return resolve.apply_resolution(project, {}) is resolve.ApplyOutcome.APPLIED


def _cmd_pdata_resolve(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pdata import resolve

    if args.choice:
        if args.all_projects:
            print(
                "ccst pdata resolve: --choice requires --project (not --all-projects)",
                file=sys.stderr,
            )
            return 2
        try:
            raw_choices = dict(_parse_resolve_choice(raw) for raw in args.choice)
        except ValueError as exc:
            print(f"ccst pdata resolve: {exc}", file=sys.stderr)
            return 2
        try:
            # narrow_choices raises the same "invalid choice" ValueError apply_resolution's own
            # runtime check does, from the same helper - so an unusable choice value still
            # reports exactly one way, whichever of the two sees it first.
            choices = resolve.narrow_choices(raw_choices)
            outcome = resolve.apply_resolution(args.project, choices)
        except ValueError as exc:
            print(f"ccst pdata resolve: {exc}", file=sys.stderr)
            return 1
        if outcome is resolve.ApplyOutcome.LOCKED:
            # Another writer holds sync_lock right now. Expected and transient, exactly like
            # rehydrate's DEFERRED above - exit 0, nothing written, and never point at `ccst pdata
            # resolve`, which would misdescribe lock contention as a conflict.
            print(
                f"ccst pdata resolve: {args.project}: another writer holds the lock - retry later"
            )
            return 0
        print(f"ccst pdata resolve: {args.project}: resolved {len(choices)} record(s)")
        return 0

    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata resolve: no project databases found", file=sys.stderr)
        return 2

    compact = args.all_projects
    outstanding = 0

    for project in projects:
        try:
            diff = resolve.diff_against_dump(project)
        except ValueError as exc:
            print(f"ccst pdata resolve: {project}: {exc}", file=sys.stderr)
            outstanding += 1
            continue

        has_diff = bool(diff.records) or bool(diff.schema_fields)
        if has_diff:
            outstanding += 1

        if not has_diff:
            closed = _close_empty_fork_if_any(project)
            if compact:
                print(f"{project}: clean (fork auto-closed)" if closed else f"{project}: clean")
            elif closed:
                print(
                    f"{project}: clean - content already matched the dump; closed the "
                    f"vector-clock fork automatically (nothing to choose between)"
                )
            else:
                print(f"{project}: clean - nothing to resolve")
            continue

        if compact:
            print(
                f"{project}: {len(diff.records)} record(s) + "
                f"{len(diff.schema_fields)} schema field(s) outstanding"
            )
            continue

        print(
            f"{project}: {len(diff.records)} record(s) + {len(diff.schema_fields)} schema "
            f"field(s) to resolve"
        )
        for rd in diff.records:
            if rd.group_mismatch:
                # Both sides' own group names, not rd.record_group: that field carries whichever
                # side happened to be available, and RecordDiff's docstring says so - printing it
                # alone in the one line whose whole point is which two names disagree would tell
                # the reader neither which side they are seeing nor what the other side's is.
                print(
                    f"  record {rd.record_id} (local group={rd.local_record_group}, "
                    f"dump group={rd.dump_record_group}): group mismatch - the same record, "
                    f"but local and dump disagree on record_group; run `ccst pdata "
                    f"rename-group` on one side so both agree - `ccst pdata resolve` cannot "
                    f"apply a local/dump choice to this one"
                )
                continue
            if rd.is_delete_vs_update:
                assert rd.local is not None and rd.dump is not None
                local_deleted = _resolve_deleted_at(rd.local) is not None
                side = (
                    "local deleted this record, dump has a live edit to it" if local_deleted
                    else "dump deleted this record, local has a live edit to it"
                )
                print(
                    f"  record {rd.record_id} (group={rd.record_group}): delete-vs-update - "
                    f"{side}"
                )
                continue
            if rd.local is None:
                print(
                    f"  record {rd.record_id} (group={rd.record_group}): dump-only "
                    f"(not present locally)"
                )
            elif rd.dump is None:
                print(
                    f"  record {rd.record_id} (group={rd.record_group}): local-only "
                    f"(not present in the dump)"
                )
            else:
                print(
                    f"  record {rd.record_id} (group={rd.record_group}): content differs "
                    f"between local and dump"
                )

        for fd in diff.schema_fields:
            side = "local only" if fd.present_locally else "dump only"
            print(f"  schema field {fd.record_group}.{fd.field_name}: {side}")

    return 1 if outstanding else 0


def _cmd_pdata_readiness_scan(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import projects
    from cc_session_tools.lib.pdata import readiness, store

    root = store.project_root(args.project)
    if not os.path.isdir(root):
        problem = projects.cannot_read("project") or f"project directory does not exist: {root}"
        print(f"ccst pdata readiness-scan: {problem}", file=sys.stderr)
        return 2
    report = readiness.scan_project(root, path_prefix=args.path)
    if args.format == "json":
        print(readiness.format_json(report))
    else:
        print(readiness.format_markdown(report, findings_only=args.findings_only))
    return 0


def _cmd_pdata_sync_check(args: argparse.Namespace) -> int:
    """The spec's "Hourly `ccsched` job" trigger: per project, rehydrate-check and - only if no
    rehydrate happened - dump-check. The whole decision lives in `pdata.sync_check` (shared with
    nothing else today, but kept out of this handler for the same reason `dump.decide_publish`
    and `rehydrate.rehydrate` are: this file holds argparse plumbing and printing, not sync
    rules). This handler is the loop, the printing, and the exit-code mapping."""
    import sqlite3

    from cc_session_tools.lib.pdata import sync_check

    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata sync-check: no project databases found", file=sys.stderr)
        return 2

    compact = args.all_projects
    counts = {outcome.value: 0 for outcome in sync_check.SyncOutcome}
    errors = 0
    worst = 0

    for project in projects:
        try:
            result = sync_check.check_project(project)
        except (OSError, ValueError, sqlite3.Error) as exc:
            # Record and continue, matching _cmd_pdata_dump/_cmd_pdata_rehydrate: one bad or
            # unreadable project must not abort the whole batch. The caught set is wider than
            # those two siblings' bare ValueError, and matches `hooks.pdata_sync`'s instead,
            # for the reason that module documents: this command's real caller is an unattended
            # ccsched job, where an uncaught sqlite3.Error on project 3 of 12 both loses the
            # other nine projects' cycle and counts as a crash toward auto-suspend. A genuinely
            # corrupt <project>.db is the concrete case - discover_projects() finds it by
            # filename, and opening it raises sqlite3.DatabaseError, not ValueError.
            print(f"ccst pdata sync-check: {project}: {exc}", file=sys.stderr)
            errors += 1
            worst = max(worst, 2)
            continue
        counts[result.outcome.value] += 1

        if result.outcome is sync_check.SyncOutcome.CONFLICT:
            # sync_check.check_project has already pushed this through notify_conflict - the only
            # channel that reaches anyone when this runs unattended. Printing it too is for the
            # human who ran the command by hand.
            worst = max(worst, 1)
            if not compact:
                print(f"ccst pdata sync-check: {project}: {result.detail}", file=sys.stderr)
        elif result.outcome is sync_check.SyncOutcome.MIGRATION_PENDING:
            # Status, not an error and not a conflict: the project waits for `ccst pdata
            # migrate-uuid`, and the doctor check and pending-migration hook report that.
            if not compact:
                status = (
                    f" (format 3 dump: {result.format3_status.value})"
                    if result.format3_status is not None else ""
                )
                print(
                    f"ccst pdata sync-check: {project}: migration pending{status} - "
                    f"{result.detail}"
                )
        elif not compact or result.outcome in (sync_check.SyncOutcome.NAME_OF_A_REPO, sync_check.SyncOutcome.ROOT_UNREADABLE):
            print(f"ccst pdata sync-check: {project}: {_sync_check_line(result)}")

    if compact:
        left_out = "".join(
            f"{outcome.value.replace('_', '-')} {counts[outcome.value]}, "
            for outcome in (sync_check.SyncOutcome.NAME_OF_A_REPO, sync_check.SyncOutcome.ROOT_UNREADABLE) if counts[outcome.value]
        )
        print(
            "ccst pdata sync-check --all-projects: "
            f"fast-forwarded {counts[sync_check.SyncOutcome.FAST_FORWARDED.value]}, "
            f"published {counts[sync_check.SyncOutcome.PUBLISHED.value]}, "
            f"unchanged {counts[sync_check.SyncOutcome.UNCHANGED.value]}, "
            f"conflict {counts[sync_check.SyncOutcome.CONFLICT.value]}, "
            f"deferred {counts[sync_check.SyncOutcome.DEFERRED.value]}, "
            f"occupied {counts[sync_check.SyncOutcome.OCCUPIED.value]}, "
            f"migration-pending {counts[sync_check.SyncOutcome.MIGRATION_PENDING.value]}, "
            f"{left_out}"
            f"errors {errors} of {len(projects)} project(s)"
        )

    # Same convention as _cmd_pdata_rehydrate's `worst`: 2 for a hard error, 1 for an unresolved
    # conflict, 0 otherwise. DEFERRED and OCCUPIED are transient, self-resolving states, not
    # findings, and contribute 0 - exactly as DEFERRED does there.
    return worst


def _cmd_pdata_migrate_uuid(args: argparse.Namespace) -> int:
    """`ccst pdata migrate-uuid`: every rule lives in `pdata.migrate_uuid`; this handler is the
    project loop, the printing and the exit status (the worst over all projects)."""
    projects = _pdata_projects(args)
    if not projects:
        print("ccst pdata migrate-uuid: no project databases found - nothing to migrate")
        return 0
    return _run_pdata_migrate_uuid(projects, write=args.write)


def _run_pdata_migrate_uuid(projects: list[Ref], *, write: bool) -> int:
    """Run `migrate_uuid.migrate_project` over `projects`, printing each report; returns the
    worst exit status."""
    import sqlite3

    from cc_session_tools.lib.pdata import migrate_uuid

    worst = 0
    for project in projects:
        try:
            result = migrate_uuid.migrate_project(project, write=write)
        except (OSError, ValueError, sqlite3.Error) as exc:
            print(f"ccst pdata migrate-uuid: {project}: {exc}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        status = migrate_uuid.exit_status(result.outcome)
        stream = sys.stderr if status else sys.stdout
        for line in migrate_uuid.render(result):
            print(line, file=stream)
        worst = max(worst, status)
    return worst


def _cmd_pdata_migration_notice(args: argparse.Namespace) -> int:
    """`ccst pdata migration-notice`: for `install-everything.sh`. Prints nothing when no project
    database is format 3; otherwise the migrate-uuid dry run for those projects, then the framed
    banner. Always exits 0 - it is advice, and must not change the installer's exit status."""
    import sqlite3

    from cc_session_tools.lib.pdata import formats, migrate_uuid, store, verify

    unmigrated: list[Ref] = []
    for project in verify.discover_projects():
        try:
            fmt = formats.database_format(store.db_path(project))
        except (formats.UnknownPdataFormatError, sqlite3.DatabaseError) as exc:
            print(f"ccst pdata migration-notice: {project}: could not read the database "
                  f"format ({exc}); see `ccst doctor`", file=sys.stderr)
            continue
        if fmt == formats.PDATA_FORMAT_INTEGER_IDS:
            unmigrated.append(project)
    if not unmigrated:
        return 0
    print(f"{formats.MIGRATE_COMMAND} --all-projects (dry run) for the format 3 projects:")
    _run_pdata_migrate_uuid(unmigrated, write=False)
    print()
    for line in migrate_uuid.install_banner(unmigrated):
        print(line)
    return 0


def _sync_check_line(result: SyncCheckResult) -> str:
    """The one-line, --project-mode wording for each non-conflict sync-check outcome."""
    from cc_session_tools.lib.pdata import sync_check

    if result.outcome is sync_check.SyncOutcome.FAST_FORWARDED:
        return f"fast-forwarded from {result.from_machine}"
    if result.outcome is sync_check.SyncOutcome.PUBLISHED:
        return f"published (machine_id={result.machine_id})"
    if result.outcome is sync_check.SyncOutcome.UNCHANGED:
        return "unchanged - nothing new to publish"
    if result.outcome is sync_check.SyncOutcome.DEFERRED:
        return "another writer holds the lock - retry later"
    if result.outcome in (sync_check.SyncOutcome.NAME_OF_A_REPO, sync_check.SyncOutcome.ROOT_UNREADABLE):
        return result.detail or ""
    return "a live session is working in this project - skipped"


# ---------- update-check status ----------


def _cmd_update_check_status(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import update_check
    from cc_session_tools.lib.update_check_refresh import refresh

    if args.refresh:
        if update_check.is_opted_out(os.environ):
            print(
                f"{update_check.OPT_OUT_ENV} is set; --refresh looks it up once anyway.",
                file=sys.stderr,
            )
        # httpx's timeout does not bound name resolution, so a hung resolver gets a hard stop.
        outcome: list[bool] = []
        worker = threading.Thread(target=lambda: outcome.append(refresh()), daemon=True)
        worker.start()
        worker.join(update_check.CHILD_WATCHDOG_S)
        if not outcome or not outcome[0]:
            print("Lookup failed, timed out or the result could not be stored.", file=sys.stderr)
            return 1
    for line in update_check.status_lines(__version__):
        print(line)
    return 0


# ---------- models status / check ----------


def _cmd_models_status() -> int:
    from cc_session_tools.lib import model_review
    from cc_session_tools.lib.update_check import OPT_OUT_ENV, is_opted_out

    record = model_review.load_record()
    print(f"{model_review.SKILL_NAME} reviewed: {record.reviewed_at}")
    for family, model in record.families.items():
        print(f"  {family}: {model}")
    print(f"check: off ({OPT_OUT_ENV} is set)" if is_opted_out(os.environ) else "check: on")
    return 0


def _cmd_models_check() -> int:
    """Everything goes to stdout: the job runner discards stderr of a run that did not crash."""
    from cc_session_tools.lib import model_review
    from cc_session_tools.lib.model_review import CheckExit
    from cc_session_tools.lib.update_check import OPT_OUT_ENV, UPGRADE_COMMAND, is_opted_out

    if is_opted_out(os.environ):
        print(f"ccst models check: off ({OPT_OUT_ENV} is set)")
        return CheckExit.UP_TO_DATE
    record = model_review.load_record()
    try:
        published = model_review.fetch_model_list()
    except model_review.ModelListError as exc:
        print(f"ccst models check: could not check {model_review.MODELS_URL}: {exc}")
        return CheckExit.COULD_NOT_CHECK
    lines = model_review.differences(record, published)
    if not lines:
        print(f"ccst models check: {model_review.SKILL_NAME} is up to date (reviewed {record.reviewed_at})")
        return CheckExit.UP_TO_DATE
    print(f"ccst models check: the {model_review.SKILL_NAME} skill needs a review (last {record.reviewed_at})")
    for line in lines:
        print(f"  {line}")
    print(f"  To fix: {UPGRADE_COMMAND}; if ccst is already the latest version, review the skill.")
    return CheckExit.REVIEW_NEEDED


# ---------- machine-identity show / confirm ----------


def _cmd_machine_identity_show(args: argparse.Namespace) -> int:
    identity = machine_identity.resolve()
    if identity.confirmed:
        print(f"{identity.machine_id} (confirmed)")
    else:
        print(
            f"{identity.machine_id} (unconfirmed - run "
            "'ccst machine-identity confirm --name <name>')"
        )
    return 0


def _cmd_machine_identity_confirm(args: argparse.Namespace) -> int:
    try:
        machine_identity.confirm(args.name)
    except ValueError as exc:
        print(f"ccst machine-identity: {exc}", file=sys.stderr)
        return 2
    print(f"Confirmed machine id: {args.name}")
    return 0


# ---------- hooks run ----------


def _cmd_hooks_allowlist(args: argparse.Namespace) -> int:
    """`ccst hooks allowlist list|add|remove|verify` - the reviewed-script allowlist store."""
    import hashlib

    from hooks import cache as cache_mod
    from hooks import script_allowlist

    verb = args.allowlist_verb
    if verb == "list":
        entries = cache_mod.allowlist_list()
        if not entries:
            print("No allowlisted scripts.")
            return 0
        for e in entries:
            print(
                f"{e.script_path}  source={e.source}  sha256={e.sha256[:8]}  added={e.added_at}  "
                f"last_used={e.last_used or '-'}  uses={e.use_count}"
            )
        return 0
    if verb == "add":
        path = Path(args.script).expanduser().resolve()
        if not path.is_file():
            print(f"error: {args.script}: not a file", file=sys.stderr)
            return 2
        root = script_allowlist.find_project_root(path.parent)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        cache_mod.allowlist_upsert(
            str(path), digest, str(root), source="manual", overwrite_source=True
        )
        print(f"Allowlisted {path} (sha256 {digest[:8]}, project {root})")
        return 0
    if verb == "remove":
        path = Path(args.script).expanduser().resolve()
        if not cache_mod.allowlist_remove(str(path)):
            print(f"error: {path} is not in the allowlist", file=sys.stderr)
            return 1
        print(f"Removed {path}")
        return 0
    # verify
    drift = 0
    entries = cache_mod.allowlist_list()
    if not entries:
        print("No allowlisted scripts.")
        return 0
    for e in entries:
        p = Path(e.script_path)
        if not p.is_file():
            print(f"MISSING  {e.script_path}")
            drift += 1
            continue
        current = hashlib.sha256(p.read_bytes()).hexdigest()
        if current != e.sha256:
            print(f"CHANGED  {e.script_path}  {e.sha256[:8]} -> {current[:8]}")
            drift += 1
        else:
            print(f"OK       {e.script_path}")
    return 1 if drift else 0


def _cmd_hooks_run(args: argparse.Namespace) -> int:
    """Dispatch to the named hook, or exit 1 (never 2) if it is unknown.

    The exit code carries meaning to Claude Code: 2 is the *blocking* code,
    and every other non-zero value is a non-blocking error that is merely
    surfaced. An unknown hook name means settings.json still registers a hook
    a later CCST removed — a stale-config problem, not a reason to block. When
    this was an argparse `choices=` constraint, argparse's own exit code (2)
    made every stale entry blocking: a stale UserPromptSubmit hook swallowed
    every prompt, and a stale Stop hook stopped the session from ever ending.
    Returning 1 degrades that to a visible warning instead.
    """
    module_path = HOOK_VERBS.get(args.hook)
    if module_path is None:
        print(
            f"ccst hooks run: unknown hook {args.hook!r}.\n"
            f"This build dispatches: {', '.join(sorted(HOOK_VERBS))}.\n"
            "If settings.json still registers this hook, remove the stale entry with:\n"
            f"    ccst hooks uninstall --hook {args.hook} --apply\n"
            "or bring every entry up to date with: ccst hooks install --apply",
            file=sys.stderr,
        )
        return 1
    module = importlib.import_module(module_path)
    rc = module.main()
    return int(rc) if rc is not None else 0


# ---------- sessions migrate / list ----------


def _cmd_sessions_migrate(args: argparse.Namespace) -> int:
    from cc_session_tools.cli.migrate_sessions_db import DEFAULT_MUTES_FILE, DEFAULT_TAGS_DIR, run_migration
    from cc_session_tools.lib import sessions_db
    from cc_session_tools.lib.roots import RootsConfigError, load_session_roots

    db_path = Path(args.sessions_db) if args.sessions_db else sessions_db.default_db_path()
    tags_dir = Path(args.tags_dir) if args.tags_dir else DEFAULT_TAGS_DIR
    mutes_file = Path(args.mutes_file) if args.mutes_file else DEFAULT_MUTES_FILE

    try:
        roots = load_session_roots()
    except RootsConfigError as e:
        print(str(e), file=sys.stderr)
        return 1

    backup_dir = sessions_db.default_db_path().parent / "migration-backups"
    return run_migration(
        dry_run=args.dry_run, db_path=db_path, tags_dir=tags_dir,
        mutes_file=mutes_file, roots=roots, backup_dir=backup_dir,
    )


def _cmd_sessions_migrate_uuid(args: argparse.Namespace) -> int:
    from cc_session_tools.cli.migrate_sessions_db import migrate_uuid
    from cc_session_tools.lib import sessions_db

    db_path = Path(args.sessions_db) if args.sessions_db else sessions_db.default_db_path()
    # --write is the only way to opt into the destructive path; --dry-run and no flag at
    # all both mean "show me what would happen" (matches this repo's other one-shot
    # migration verbs' --dry-run/no-flag-writes pattern - see design.md Decision 10 in
    # openspec/changes/release-3-0-0/).
    return migrate_uuid(db_path=db_path, dry_run=not args.write)


def _yyyymmdd(value: str) -> str:
    if len(value) != 8 or not value.isdigit():
        raise argparse.ArgumentTypeError(f"{value!r} is not a YYYYMMDD date")
    return value


def _cmd_sessions_backfill(args: argparse.Namespace) -> int:
    import sqlite3

    from cc_session_tools.lib import sessions_backfill, sessions_db
    from cc_session_tools.lib.roots import RootsConfigError, load_session_roots

    db_path = Path(args.sessions_db) if args.sessions_db else sessions_db.default_db_path()
    try:
        roots = load_session_roots()
    except RootsConfigError as e:
        print(str(e), file=sys.stderr)
        return 1
    try:
        pre_uuid = sessions_db.pre_uuid_sessions_table(db_path)
    except sqlite3.DatabaseError as exc:
        print(f"cannot read {db_path}: {exc} - not a valid sessions.db; nothing was changed",
              file=sys.stderr)
        return 1
    if pre_uuid:
        print(f"{db_path} is on the pre-3.0.0 schema; run `ccst sessions migrate-uuid --write` first. "
              "Nothing was changed.", file=sys.stderr)
        return 1
    report = sessions_backfill.backfill(
        roots, path=db_path, execute=args.execute, since=args.since, before=args.before,
    )
    print(sessions_backfill.format_report(report, execute=args.execute))
    return 0


def _cmd_sessions_list(args: argparse.Namespace) -> int:
    from cc_session_tools.lib import sessions_db

    db_path = Path(args.sessions_db) if args.sessions_db else None
    rows = sessions_db.list_sessions(path=db_path)
    if not rows:
        print("No sessions recorded in sessions.db.")
        return 0

    rows = sorted(rows, key=lambda r: r.start_date, reverse=True)
    if args.json:
        import json as _json
        print(_json.dumps([
            {
                "basename": r.basename,
                "uuid": r.uuid,
                "project_dir": str(r.project_dir),
                "start_date": r.start_date,
                "last_opened": r.last_opened,
                "last_active": r.last_active,
                "machine": r.machine,
            }
            for r in rows
        ]))
        return 0

    name_w = max(len(r.basename) for r in rows)
    for r in rows:
        # uuid always printed (not just when a basename has multiple forks): a stable
        # per-row identifier belongs in a --json-adjacent debug listing regardless, and
        # omitting it for the common single-fork case would make forked vs. unforked
        # basenames print in two different formats, which is worse for a `grep`-able tool.
        print(
            f"{r.basename:<{name_w}}  uuid={r.uuid}  "
            f"opened={_fmt_ts(r.last_opened)}  active={_fmt_ts(r.last_active)}  "
            f"machine={r.machine or 'unknown'}  {r.project_dir}"
        )
    return 0


def _cmd_repair_sessions_uuid(args: argparse.Namespace) -> int:
    """`ccst repair sessions --uuid`: inspect/resolve sessions_migration_ambiguous rows
    left by `ccst sessions migrate-uuid` for a basename whose uuid it could not confidently
    resolve at migration time. Separate from _cmd_repair_sessions' non-absolute-project_dir
    repair - a different table, a different kind of corruption - dispatched here by the
    shared --uuid flag rather than a second `repair` verb, matching this command's existing
    single-verb-multiple-concerns shape."""
    from cc_session_tools.cli.migrate_sessions_db import resolve_all_uuids_for_basename
    from cc_session_tools.lib import sessions_db

    db_path = Path(args.sessions_db) if args.sessions_db else sessions_db.default_db_path()

    if args.forget:
        project_dir_str, basename = args.forget
        removed = sessions_db.delete_ambiguous_row(Path(project_dir_str), basename, path=db_path)
        if removed:
            print(f"Forgot ambiguous row: {project_dir_str} / {basename}")
            return 0
        print(f"No ambiguous row found for {project_dir_str} / {basename}", file=sys.stderr)
        return 1

    rows = sessions_db.list_ambiguous_rows(path=db_path)
    if not rows:
        print("No migration-ambiguous sessions.db rows found.")
        return 0

    if not args.execute:
        for row in rows:
            print(
                f"  {row.project_dir} / {row.basename}  reason={row.reason}  "
                f"flagged_at={row.flagged_at}"
            )
        print()
        print(
            "Dry-run: re-run with --execute to attempt re-resolving each row from its "
            "transcripts now (a session discovered since the migration may resolve cleanly "
            "today), or pass --forget PROJECT_DIR BASENAME to discard one outright."
        )
        return 0

    resolved_count = 0
    for row in rows:
        uuids = resolve_all_uuids_for_basename(row.project_dir, row.basename)
        if len(uuids) == 1:
            sessions_db.resolve_ambiguous_row(row.project_dir, row.basename, uuids[0], path=db_path)
            print(f"  resolved: {row.project_dir} / {row.basename} -> {uuids[0]}")
            resolved_count += 1
        else:
            print(
                f"  still ambiguous ({len(uuids)} matching transcript(s)): "
                f"{row.project_dir} / {row.basename}",
                file=sys.stderr,
            )
    print(f"{resolved_count}/{len(rows)} row(s) resolved.")
    return 0


def _cmd_repair_sessions(args: argparse.Namespace) -> int:
    import sqlite3

    from cc_session_tools.lib import db as db_lib
    from cc_session_tools.lib import sessions_db, sessions_repair
    from cc_session_tools.lib.roots import RootsConfigError, load_session_roots

    if args.uuid:
        return _cmd_repair_sessions_uuid(args)

    db_path = Path(args.sessions_db) if args.sessions_db else sessions_db.default_db_path()
    try:
        roots = load_session_roots()
    except RootsConfigError as e:
        print(str(e), file=sys.stderr)
        return 1

    # sqlite3.connect() (and the online backup API below) open lazily and
    # only fail once a statement actually touches the file, so a corrupt-
    # but-existing sessions.db reaches this try, not the exists() check
    # above. This is the tool users are told to run to fix store corruption
    # - both the backup step and the repair itself must fail loudly with a
    # clear message here, not a raw traceback.
    try:
        if args.execute:
            if not db_path.exists():
                # sqlite3.connect() auto-creates an empty file, so without this
                # check db_lib.backup_to() below would silently back up (and
                # repair() would open) a brand-new, empty sessions.db instead
                # of failing loudly on the mistake.
                print(f"No sessions.db found at {db_path} — nothing to back up or repair.", file=sys.stderr)
                return 1
            backup_dir = db_path.parent / "repair-backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup_path = backup_dir / f"sessions-{stamp}.db"
            db_lib.backup_to(db_path, backup_path)
            print(f"Backed up sessions.db to {backup_path}")

        report = sessions_repair.repair(roots, path=db_path, dry_run=not args.execute)
    except sqlite3.DatabaseError as exc:
        print(f"{db_path} exists but failed to open: {exc}", file=sys.stderr)
        return 1
    if not any((report.repaired, report.unresolved, report.ambiguous, report.conflicts)):
        print("No non-absolute project_dir rows found in sessions.db.")
        return 0

    verb = "fixed" if args.execute else "would fix"
    for basename, new_dir in report.repaired:
        print(f"  {verb}: {basename} -> {new_dir}")
    for basename in report.unresolved:
        print(
            f"  UNRESOLVED (no on-disk cc-sessions/{basename} under any root): {basename}",
            file=sys.stderr,
        )
    for basename, candidates in report.ambiguous.items():
        print(f"  AMBIGUOUS ({len(candidates)} candidates, skipped): {basename}", file=sys.stderr)
    for basename in report.conflicts:
        print(
            f"  CONFLICT (a correct row for this basename already exists, skipped): {basename}",
            file=sys.stderr,
        )

    if not args.execute and report.repaired:
        print(f"\n{len(report.repaired)} row(s) would be repaired. Re-run with --execute to apply.")
    return 1 if (report.unresolved or report.ambiguous or report.conflicts) else 0


def _fmt_ts(epoch: float) -> str:
    if not epoch:
        return "(never)"
    import datetime as _dt
    return _dt.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")


# ---------- migrate ccsched ----------


def _cmd_migrate_ccsched(args: argparse.Namespace) -> int:
    from cc_session_tools.cli.migrate_ccsched import main as migrate_main

    argv: list[str] = []
    if args.old_dir:
        argv += ["--old-dir", args.old_dir]
    if args.backup_dir:
        argv += ["--backup-dir", args.backup_dir]
    if args.dry_run:
        argv.append("--dry-run")
    return migrate_main(argv)


def _cmd_migrate_ccmsg(args: argparse.Namespace) -> int:
    from cc_session_tools.cli.migrate_ccmsg import main as migrate_main

    argv: list[str] = []
    if args.old_root:
        argv += ["--old-root", args.old_root]
    if args.backup_dir:
        argv += ["--backup-dir", args.backup_dir]
    if args.dry_run:
        argv.append("--dry-run")
    return migrate_main(argv)


def _cmd_migrate_telemetry(args: argparse.Namespace) -> int:
    from cc_session_tools.cli.migrate_telemetry import main as migrate_main

    argv: list[str] = []
    if args.source_dir:
        argv += ["--source-dir", args.source_dir]
    if args.dest_dir:
        argv += ["--dest-dir", args.dest_dir]
    if args.dry_run:
        argv.append("--dry-run")
    return migrate_main(argv)


_MIGRATE_ALL_BANNER = (
    "Migrating all legacy data stores (ccmsg, ccsched, sessions, telemetry) into\n"
    "the SQLite stores under ~/.local/share/claude/. Each step is non-destructive\n"
    "(write, verify, tar-backup — old files are only ever removed after a\n"
    "successful verify).\n\n"
    "IMPORTANT: run this from a plain terminal, NOT from inside a Claude Code\n"
    "session. The ccmsg/ccsched/telemetry steps delete their own already-backed-up\n"
    "old files as a final step, and the bash-hard-deny PreToolUse hook statically\n"
    "blocks any script containing a delete call — there is no bypass for this."
)


def _migrate_all_sessions_step(args: argparse.Namespace) -> int:
    """The sessions step of `migrate all`: the legacy import writes uuid-keyed rows, so a
    pre-uuid `sessions.db` is rebuilt first (`sessions migrate-uuid`, with its own backup and
    concurrent-writer guard). A failed or refused rebuild skips the import."""
    import sqlite3

    from cc_session_tools.cli.migrate_sessions_db import migrate_uuid
    from cc_session_tools.lib import sessions_db

    db_path = sessions_db.default_db_path()
    try:
        pre_uuid = sessions_db.pre_uuid_sessions_table(db_path)
    except sqlite3.DatabaseError as exc:
        print(f"cannot read {db_path}: {exc} - not a valid sessions.db; nothing was changed",
              file=sys.stderr)
        return 1
    if pre_uuid:
        print(f"{db_path} is on the pre-3.0.0 schema - rebuilding it first "
              "(`ccst sessions migrate-uuid`) so the legacy import can write to it.")
        try:
            rc = migrate_uuid(db_path=db_path, dry_run=args.dry_run)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if rc != 0:
            return rc
        if args.dry_run:
            print("The legacy import's own dry-run is skipped until the rebuild has run.")
            return 0
    return _cmd_sessions_migrate(argparse.Namespace(
        dry_run=args.dry_run, sessions_db=None, tags_dir=None, mutes_file=None))


def _cmd_migrate_all(args: argparse.Namespace) -> int:
    print(_MIGRATE_ALL_BANNER)

    steps: list[tuple[str, object]] = [
        ("sessions", lambda: _migrate_all_sessions_step(args)),
        ("ccmsg", lambda: _cmd_migrate_ccmsg(argparse.Namespace(
            old_root=None, backup_dir=None, dry_run=args.dry_run))),
        ("ccsched", lambda: _cmd_migrate_ccsched(argparse.Namespace(
            old_dir=None, backup_dir=None, dry_run=args.dry_run))),
        ("telemetry", lambda: _cmd_migrate_telemetry(argparse.Namespace(
            source_dir=None, dest_dir=None, dry_run=args.dry_run))),
    ]

    overall_rc = 0
    failed: list[str] = []
    for name, step in steps:
        print(f"\n=== {name} ===")
        rc = step()  # type: ignore[operator]
        if rc != 0:
            overall_rc = rc
            failed.append(name)

    print()
    if failed:
        print(f"Steps that failed: {', '.join(failed)}. Review the ERROR/ABORT/refusal lines "
              "above; a failed step leaves its own old files untouched and is safe to re-run.")
    elif args.dry_run:
        print("Dry run complete — re-run without --dry-run once you're satisfied.")
    else:
        print("All migrations attempted. Review any ERROR/ABORT lines above; a "
              "non-zero step leaves its own old files untouched and is safe to re-run.")
    return overall_rc


# ---------- ccsched-jobs install ----------


def _cmd_ccsched_jobs_install(args: argparse.Namespace) -> int:
    """Register CCST's bundled ccsched jobs (lib/scheduler/bundled_jobs.py) if not already
    present. Idempotent and non-destructive: an existing job id is left completely untouched,
    even if its cadence/timeout has since been hand-edited — a human may have deliberately
    edited it via `ccsched edit`, and silently stomping that on every re-run would be a
    surprising footgun. "Already there" is decided by an explicit membership check against
    registry.load_registry()'s existing ids before add_job is ever called, not by attempting the
    add and catching ccsched add's own duplicate-id RegistryError (this repo's "no exceptions
    for control flow" coding standard rules that out).

    An already-registered job that no longer matches its bundled definition — hand-edited fields,
    or disabled — is reported as such rather than silently counted as "already registered", so an
    upgrade (this command is one of install-everything's steps, so it runs on every version
    bump) tells the operator they are out of sync with the shipped source instead of staying
    quiet about it. Neither state is ever auto-corrected here; `ccst doctor` surfaces the same
    two states on an ongoing basis via `check_ccsched_job_registered`.

    A bundled job id that is missing but was previously installed on this machine (per
    registry.bundled_install_ids() — a tombstone-free record `ccsched remove` cannot erase) means
    the operator deliberately removed it, not that this machine has simply never seen it; it is
    reported as "deleted" and never silently re-added — re-adding an intentional deletion on
    every version bump would defeat the point of removing it. `--reinstall JOB_ID` (repeatable)
    is the explicit override that brings one back.

    A registered job whose command runs a script its bundled definition replaces
    (`BundledJob.replaces_scripts`, e.g. another tool's bash version of a self-improvement job)
    is reported as a conflicting definition with the migration steps and never recorded as
    installed by CCST."""
    from cc_session_tools.lib.scheduler import bundled_jobs, registry, state
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    existing = {spec.job_id: spec for spec in registry.load_registry()}
    ever_installed = registry.bundled_install_ids()
    reinstall_requested = set(args.reinstall or [])
    now = state.format_ts(datetime.datetime.now(datetime.timezone.utc))

    for job in bundled_jobs.BUNDLED_CCSCHED_JOBS:
        spec = existing.get(job.job_id)
        script = None if spec is None else bundled_jobs.replaced_script(spec, job)
        if script is not None:
            # Another tool's version of this job, not a customised copy of ours: left alone,
            # and not recorded as installed by CCST, so removing it lets the next install
            # register the bundled job without --reinstall.
            print(
                f"  conflicting definition (not touched): {job.job_id} - "
                f"{bundled_jobs.replaced_script_hint(job.job_id, script)}"
            )
            continue
        if spec is not None:
            changed_detail = bundled_jobs.diff_from_bundled_detail(spec, job)
            if changed_detail:
                field_word = "field differs" if len(changed_detail) == 1 else "fields differ"
                print(
                    f"  changed (not touched): {job.job_id} - {len(changed_detail)} "
                    f"{field_word} from the bundled definition:"
                )
                print(bundled_jobs.render_field_diffs(changed_detail))
                print(
                    f"  run 'ccsched edit {job.job_id}' to realign, or leave as your "
                    f"intentional customization"
                )
            elif not spec.enabled:
                print(f"  disabled (not touched): {job.job_id} - run 'ccsched enable {job.job_id}' to re-enable")
            else:
                print(f"  already registered: {job.job_id}")
            if args.apply and job.job_id not in ever_installed:
                registry.mark_bundled_installed(job.job_id, now)
            continue

        if job.job_id in ever_installed and job.job_id not in reinstall_requested:
            print(
                f"  deleted (not re-added): {job.job_id} - was previously installed and has "
                f"since been removed; pass --reinstall {job.job_id} to bring it back"
            )
            continue

        if not args.apply:
            verb = "would reinstall" if job.job_id in ever_installed else "would register"
            print(f"  {verb}: {job.job_id}")
            continue
        new_spec = validate_job_fields(
            job_id=job.job_id, cadence=job.cadence, coalesce=job.coalesce,
            command=list(job.command), surface=job.surface, enabled=True,
            catchup_window=job.catchup_window, timeout=job.timeout,
            success_exit_codes=job.success_exit_codes,
        )
        registry.add_job(new_spec)
        registry.mark_bundled_installed(job.job_id, now)
        print(f"  {'reinstalled' if job.job_id in ever_installed else 'registered'}: {job.job_id}")

    if not args.apply:
        print("\nDry run — re-run with --apply to register any missing job(s)")
    return 0


# ---------- install-everything ----------


def run_install_everything(
    *,
    apply: bool,
    stream: TextIO,
    health_check: bool,
    no_pypi: bool = False,
    skills_target: str | None = None,
    hooks_target: str | None = None,
    fragments_dir: str | None = None,
    claude_md_target: str | None = None,
) -> int:
    """Run the install steps, optionally followed by a health check.

    Returns the worst rc the steps produced; the health check's own rc is
    deliberately not part of it, matching the diagnostic-not-gate role it has
    always had here.

    `stream` receives every step's progress output. The step functions
    print to stdout directly, so the loop runs under
    contextlib.redirect_stdout(stream): the CLI adapter passes sys.stdout (a
    no-op passthrough) and install_sync.ensure_synced passes a StringIO it
    discards on success. Auto-apply must not write to stdout at all -
    `ccst sessions list --json` emits machine-readable stdout, and
    scheduler/worker.py carries a job's stdout into the ledger as its recorded
    findings.

    `health_check=False` is what auto-apply uses: the steps are fast (the git
    hooks one asks git once per repository), the trailing `ccst doctor` is ~1.55 s dominated by its PyPI network call.
    An auto-apply is not a diagnostic run and must not take a network
    dependency on someone else's command.
    """
    from cc_session_tools.lib import git_hooks, global_ignore

    given_hooks_target = hooks_target
    hooks_target = hooks_target or str(Path.home() / ".claude" / "settings.json")

    steps: list[tuple[str, str, object]] = [
        (
            "Skills",
            "skills",
            argparse.Namespace(source=None, target=skills_target, apply=apply, force=False),
        ),
        (
            "Hooks",
            "hooks",
            argparse.Namespace(
                source=None,
                hook=None,
                target=hooks_target,
                apply=apply,
            ),
        ),
        (
            "Shell helpers",
            "shell",
            argparse.Namespace(
                apply=apply,
                fragments_dir=[fragments_dir] if fragments_dir else None,
            ),
        ),
        (
            "Global CLAUDE.md",
            "claude-md",
            argparse.Namespace(target=claude_md_target, apply=apply),
        ),
        (
            "Scheduled jobs",
            "ccsched-jobs",
            argparse.Namespace(apply=apply, reinstall=[]),
        ),
    ]
    # A run with a target of its own is a trial or a test: it must not reach the real hooks folders and ignore file.
    own_targets = any((skills_target, given_hooks_target, fragments_dir, claude_md_target))
    if not own_targets and not git_hooks.switched_off():
        steps.append(("Git hooks", "git-hooks", argparse.Namespace(verb="install-hooks", apply=apply)))
    if not own_targets and not global_ignore.switched_off():
        steps.append(("Git ignore", "git-ignore", argparse.Namespace(apply=apply)))

    dispatch: dict[str, object] = {
        "skills": _cmd_skills_install,
        "hooks": _cmd_hooks_install,
        "shell": _cmd_shell_install,
        "claude-md": _cmd_claude_md_install,
        "ccsched-jobs": _cmd_ccsched_jobs_install,
        "git-hooks": _git_hooks_step,
        "git-ignore": _git_ignore_step,
    }

    # +1 accounts for the trailing health check, which isn't itself a `steps` entry.
    total_steps = len(steps) + (1 if health_check else 0)
    overall_rc = 0
    with contextlib.redirect_stdout(stream):
        for i, (label, key, step_args) in enumerate(steps, start=1):
            print(f"\n=== {i}/{total_steps}  {label} ===")
            rc = dispatch[key](step_args)  # type: ignore[operator]
            if rc != 0:
                overall_rc = rc

        if apply and overall_rc == 0:
            import sqlite3

            from cc_session_tools.lib import install_sync
            try:
                install_sync.record_synced(__version__)
            except sqlite3.DatabaseError as exc:
                # A corrupt sessions.db must not erase the install steps'
                # already-successful work (and their printed summary) that ran
                # just above - print a clear warning and continue. Letting this
                # propagate would also be self-defeating: this is the exact
                # command the out-of-sync warning tells a user to run.
                print(
                    f"  warning: could not record the install-everything sync marker "
                    f"({exc}) - sessions.db may be corrupt; run `ccst repair sessions` "
                    "to investigate",
                    file=sys.stderr,
                )

        if health_check:
            print(f"\n=== {total_steps}/{total_steps}  Health check ===")
            _cmd_doctor(
                argparse.Namespace(
                    settings=None,
                    skills_dir=None,
                    no_pypi=no_pypi,
                    drift=False,
                    mute=None,
                    unmute=None,
                    repo=None,
                    project=None,
                    list_mutes=False,
                    mutes_file=None,
                    mode=None,
                )
            )

        if not apply:
            print("\nDry run complete — re-run with --apply to write all changes.")
        else:
            print("\nAll install steps complete.")
    return overall_rc


def _cmd_install_everything(args: argparse.Namespace) -> int:
    """argparse adapter for run_install_everything: the interactive CLI path,
    which streams to stdout and always ends with the health check."""
    from cc_session_tools.lib.claude_md_offer import offer_optional_sections
    from cc_session_tools.lib.doctor_mutes import default_mutes_path

    # A run with a target of its own is a trial, as in run_install_everything.
    targets = (getattr(args, name, None) for name in ("skills_target", "hooks_target", "fragments_dir", "claude_md_target"))
    if args.apply and not any(targets):
        # Before the steps, so that the health check at the end sees the answer.
        offer_optional_sections(Path.home() / ".claude" / "CLAUDE.md", mutes_path=default_mutes_path())
    return run_install_everything(
        apply=args.apply,
        stream=sys.stdout,
        health_check=True,
        no_pypi=args.no_pypi,
        skills_target=getattr(args, "skills_target", None),
        hooks_target=getattr(args, "hooks_target", None),
        fragments_dir=getattr(args, "fragments_dir", None),
        claude_md_target=getattr(args, "claude_md_target", None),
    )


def _cmd_self_improvement(args: argparse.Namespace) -> int:
    """ccst self-improvement <verb>. Every verb exits 0 on a completed run, whatever it found:
    outcomes are reported in the output, the state files and (for failures) Telegram."""
    from cc_session_tools.lib.scheduler.notify import send_telegram
    from cc_session_tools.lib.self_improvement import nudge, report, review, signals, state

    if args.verb == "collect-signals":
        snapshot = signals.run(escalate_on_fail=not args.no_escalate, notify=send_telegram)
        print(snapshot.summary_line())
        return 0
    if args.verb == "auto-review":
        print(review.run(force=args.force, notify=send_telegram))
        return 0
    if args.verb == "nudge":
        print(nudge.due_message(state.state_dir()) or "no review due")
        return 0
    if args.verb == "init":
        return _self_improvement_init()
    if args.verb == "record-review":
        line = state.interactive_line(
            args.mode, findings=args.findings, applied=args.applied, deferred=args.deferred
        )
        state.append_log_line(state.state_dir(), line)
        print(line)
        return 0
    for line in report.status_lines(state.state_dir()):
        print(line)
    return 0


def _self_improvement_init() -> int:
    """ccst self-improvement init: create the backlog, never touching an existing one."""
    from cc_session_tools.lib.self_improvement import state

    path = state.backlog_path()
    result = state.init_backlog()
    if result is state.InitResult.CREATED:
        print(f"created {path} - the self-improvement loop is set up")
        return 0
    if result is state.InitResult.ALREADY_SET_UP:
        print(f"{path} already exists with an Inbox - the loop is set up; nothing changed")
        return 0
    if result is state.InitResult.UNREADABLE:
        print(
            f"{path} exists but cannot be read (a dangling symlink, a directory or no read "
            "permission); nothing was changed - fix or move it, then run init again",
            file=sys.stderr,
        )
        return 1
    print(
        f"{path} exists but has no line that is exactly `## Inbox`; add one (nothing was "
        "changed) to set up the loop",
        file=sys.stderr,
    )
    return 1


def _cmd_context_override(args: argparse.Namespace) -> int:
    """ccst context-override [on|off|status] - the CLI half of the /context-override
    skill. Reads CLAUDE_CODE_SESSION_ID exactly as the ported bash script did."""
    from cc_session_tools.lib import context_overrides

    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not session_id:
        print(
            "context-override: CLAUDE_CODE_SESSION_ID is not set; cannot key the flag to this session.",
            file=sys.stderr,
        )
        return 1

    action = args.action
    if action == "on":
        context_overrides.set_override(session_id, "on")
        print("Context-window override ON for this session.")
        print("The 150k/200k warnings are silenced until you run /context-override off or the session ends.")
        return 0
    if action == "off":
        context_overrides.set_override(session_id, "off")
        print("Context-window override OFF. The 150k/200k warnings will appear again.")
        return 0
    # action == "status" - the only remaining choice. The subparser's
    # choices=["on", "off", "status"] already rejects anything else before
    # this function ever runs, so there is no unknown-action branch here.
    state = "ON" if context_overrides.get_override(session_id) else "OFF"
    print(f"Context-window override is {state} for this session.")
    return 0


# ---------- arg parser ----------


def _days_ahead(text: str) -> int:
    from cc_session_tools.lib.pm import due

    days = int(text)
    if not 0 <= days <= due.MAX_DAYS:
        raise argparse.ArgumentTypeError(f"must be between 0 and {due.MAX_DAYS}")
    return days


def _cmd_pm(args: argparse.Namespace) -> int:
    import sqlite3

    from cc_session_tools.lib import projects
    from cc_session_tools.lib.pdata import service, verify

    if args.verb == "status" and args.project is not None and args.project.kind == "repo" and projects.exists(args.project):
        print(f"ccst pm status: {projects.RepoHasNoRecords(args.project)}", file=sys.stderr)
        print(f"{args.project}: not adopted, 0 record(s) break the standard")
        return 0
    if not _find_project_records(args, f"ccst pm {args.verb}"):
        return 2
    if args.verb == "due":
        return _cmd_pm_due(args)
    project: Ref | None = args.project
    if args.verb in ("link", "show"):
        assert project is not None  # --project is required by the parser
        reason = _pdata_gate_reason(args.verb, project)
        if reason is not None:
            print(f"ccst pm {args.verb}: {reason}", file=sys.stderr)
            return 2
    if args.verb in ("adopt", "unadopt"):
        assert project is not None  # --project is required by the parser
        # Adopting a mistyped name, or another letter case of a real one, would make a second store.
        reason = _pdata_gate_reason(args.verb, project) or projects.unknown_project(project)
        if reason is not None:
            print(f"ccst pm {args.verb}: {reason}", file=sys.stderr)
            return 2
    try:
        if args.verb in ("adopt", "unadopt"):
            return _cmd_pm_adopt(args)
        if args.verb in ("link", "show"):
            return _cmd_pm_links(args)
        if args.verb == "overview":
            return _cmd_pm_overview(args)
        return _cmd_pm_status(verify.discover_projects() if project is None else [project])
    except (OSError, sqlite3.Error, ValueError, service.RecordNotFoundError) as exc:
        print(f"ccst pm {args.verb}: {exc!r}", file=sys.stderr)
        return 1


def _cmd_pm_adopt(args: argparse.Namespace) -> int:
    from cc_session_tools.lib.pm import adoption, standard

    if not args.write:
        print(f"would {args.verb} {args.project}; re-run with --write")
    elif args.verb == "adopt":
        adoption.adopt(args.project)
        print(f"adopted: {args.project}")
        print(f"add this to the project's CLAUDE.md:\n\n{adoption.PROJECT_GUIDANCE}")
    else:
        adoption.unadopt(args.project)
        print(f"not adopted: {args.project}")
    if args.verb == "adopt":
        for line in standard.violations(args.project):
            print(f"  breaks the standard: {line}")
    return 0


def _cmd_pm_overview(args: argparse.Namespace) -> int:
    import sqlite3
    from dataclasses import asdict
    from datetime import date

    from cc_session_tools.lib.pdata import verify
    from cc_session_tools.lib.pm import due, overview

    found: list[overview.ProjectOverview] = []
    status = 0
    for project in verify.discover_projects() if args.all_projects else [args.project]:
        try:
            one = overview.collect(project, today=date.today())
        except due.NoStoreError as exc:
            print(f"ccst pm overview: {exc}", file=sys.stderr)
            return 2
        except (OSError, sqlite3.Error, ValueError) as exc:
            print(f"ccst pm overview: could not read {project}: {exc}", file=sys.stderr)
            status = 1
            continue
        if not (args.all_projects and one.empty):
            found.append(one)
    if args.format == "json":
        print(json.dumps([{**asdict(one), **one.project.fields} for one in found], indent=2))
    elif found:
        print("\n".join(overview.render(one) for one in found))
    elif status == 0:
        print("nothing to show")
    return status


def _cmd_pm_links(args: argparse.Namespace) -> int:
    from dataclasses import asdict

    from cc_session_tools.lib.pm import links, standard

    try:
        if args.verb == "show":
            found = links.view(args.project, args.ws_id)
            print(json.dumps(asdict(found), indent=2) if args.format == "json" else links.render(found))
        elif args.remove:
            links.unlink(args.project, args.workstream, args.target)
            print(f"unlinked {args.target} from {args.workstream}")
        else:
            links.link(args.project, args.workstream, args.target)
            print(f"linked {args.target} to {args.workstream}")
    except standard.StandardError as exc:
        print(f"ccst pm {args.verb}: {exc}", file=sys.stderr)
        return 2
    return 0


def _cmd_pm_status(projects: list[Ref]) -> int:
    import sqlite3

    from cc_session_tools.lib.pm import standard

    status = 0
    for project in projects:
        try:
            state = "adopted" if standard.is_adopted(project) else "not adopted"
            broken = standard.violations(project)
        except (OSError, sqlite3.Error, ValueError) as exc:
            print(f"ccst pm status: could not read {project}: {exc}", file=sys.stderr)
            status = 1
            continue
        print(f"{project}: {state}, {len(broken)} record(s) break the standard")
        for line in broken:
            print(f"  {line}")
    return status


def _cmd_pm_due(args: argparse.Namespace) -> int:
    import sqlite3
    from dataclasses import asdict
    from datetime import date

    from cc_session_tools.lib.pdata import verify
    from cc_session_tools.lib.pm import due

    today = date.today()
    projects = verify.discover_projects() if args.all_projects else [args.project]
    reports: list[due.DueReport] = []
    status = 0
    for project in projects:
        try:
            report = due.collect(project, today=today, days=args.days)
        except due.NoStoreError as exc:
            print(f"ccst pm due: {exc}", file=sys.stderr)
            return 2
        except (OSError, sqlite3.Error, ValueError) as exc:
            print(f"ccst pm due: could not read {project}: {exc}", file=sys.stderr)
            status = 1
            continue
        if not (args.all_projects and report.empty):
            reports.append(report)

    if args.format == "json":
        rows = [{**asdict(r), **r.project.fields} for r in reports]
        print(json.dumps(rows, default=date.isoformat, indent=2))
        return status
    for report in reports:
        print(f"{report.project}: {due.counts_line(report)}")
        for item in report.overdue + report.soon:
            print(due.item_line(item, today=today))
        for workstream in report.stale:
            checked = workstream.last_verified_at or "never"
            print(f"  stale {workstream.ws_id} {workstream.name} ({workstream.state}), checked {checked}")
    if not reports and status == 0:
        print("nothing due")
    return status


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ccst",
        description="Claude Code Session Tools umbrella CLI",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="noun", metavar="<noun>")

    # ---- hooks ----
    hooks_parser = sub.add_parser("hooks", help="Hook management commands")
    hooks_sub = hooks_parser.add_subparsers(dest="verb", metavar="<verb>")
    hooks_sub.required = True

    # hooks install
    install_parser = hooks_sub.add_parser(
        "install",
        help="Merge hook entries from the bundled set (or --source) into a target settings.json",
    )
    install_parser.add_argument(
        "--source",
        default=None,
        metavar="PATH",
        help="Source settings.json to read hook entries from (default: bundled hooks-bundle.json)",
    )
    install_parser.add_argument(
        "--hook",
        default=None,
        metavar="NAME",
        help="Install only the named hook from the bundle (e.g. session-tag)",
    )
    install_parser.add_argument(
        "--target",
        default=str(Path.home() / ".claude/settings.json"),
        metavar="PATH",
        help="Target settings.json to merge hooks into",
    )
    install_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes (default: dry run)",
    )

    # hooks uninstall
    uninstall_parser = hooks_sub.add_parser(
        "uninstall",
        help="Remove ccst hook entries from a target settings.json",
    )
    uninstall_parser.add_argument(
        "--hook",
        default=None,
        metavar="NAME",
        help="Remove only the named hook (e.g. session-tag); default: remove all ccst hooks",
    )
    uninstall_parser.add_argument(
        "--target",
        default=str(Path.home() / ".claude/settings.json"),
        metavar="PATH",
        help="Target settings.json to remove hooks from",
    )
    uninstall_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes (default: dry run)",
    )

    # hooks allowlist
    allowlist_parser = hooks_sub.add_parser(
        "allowlist",
        help="Manage the bash-security-review reviewed-script allowlist",
    )
    allowlist_sub = allowlist_parser.add_subparsers(dest="allowlist_verb", metavar="<action>")
    allowlist_sub.required = True
    allowlist_sub.add_parser("list", help="List allowlisted scripts")
    allowlist_add = allowlist_sub.add_parser(
        "add", help="Allowlist a script at its current content hash (you vouch for it)"
    )
    allowlist_add.add_argument("script", metavar="<script>", help="Path to the script")
    allowlist_remove = allowlist_sub.add_parser("remove", help="Remove a script from the allowlist")
    allowlist_remove.add_argument("script", metavar="<script>", help="Path to the script")
    allowlist_sub.add_parser(
        "verify", help="Report allowlisted scripts that changed or no longer exist (exit 1 on drift)"
    )

    # hooks run
    run_parser = hooks_sub.add_parser(
        "run",
        help="Run a Claude Code hook by name (reads event payload from stdin)",
    )
    # Deliberately no choices=: argparse rejects an unknown value by exiting 2,
    # which is Claude Code's blocking exit code. _cmd_hooks_run validates the
    # name itself and exits 1 so a stale settings.json entry warns rather than
    # wedges. See _cmd_hooks_run's docstring.
    run_parser.add_argument(
        "hook",
        metavar="<name>",
        help="Hook to run: " + ", ".join(sorted(HOOK_VERBS)),
    )

    # ---- skills ----
    skills_parser = sub.add_parser("skills", help="Skill management commands")
    skills_sub = skills_parser.add_subparsers(dest="verb", metavar="<verb>")
    skills_sub.required = True

    # skills install
    skills_install_parser = skills_sub.add_parser(
        "install",
        help="Symlink bundled skills into ~/.claude/skills/ (dry run by default)",
    )
    skills_install_parser.add_argument(
        "--source",
        default=None,
        metavar="DIR",
        help="Source skills/ directory (default: bundled skills/)",
    )
    skills_install_parser.add_argument(
        "--target",
        default=None,
        metavar="DIR",
        help="Target directory for symlinks (default: ~/.claude/skills/)",
    )
    skills_install_parser.add_argument(
        "--apply",
        action="store_true",
        help="Create symlinks (default: dry run)",
    )
    skills_install_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing non-symlink files (moves them to <name>.bak-<timestamp>)",
    )

    # skills uninstall
    skills_uninstall_parser = skills_sub.add_parser(
        "uninstall",
        help="Remove bundled skill symlinks from ~/.claude/skills/ (dry run by default)",
    )
    skills_uninstall_parser.add_argument(
        "--skill",
        default=None,
        metavar="NAME",
        help="Remove only the named skill; default: remove all bundled skill symlinks",
    )
    skills_uninstall_parser.add_argument(
        "--target",
        default=None,
        metavar="DIR",
        help="Target directory (default: ~/.claude/skills/)",
    )
    skills_uninstall_parser.add_argument(
        "--apply",
        action="store_true",
        help="Remove symlinks (default: dry run)",
    )
    skills_uninstall_parser.add_argument(
        "--force",
        action="store_true",
        help="Remove even if the path is not a symlink",
    )

    # ---- doctor ----
    doctor_parser = sub.add_parser(
        "doctor",
        help="Health-check: PATH, env vars, settings.json, hooks, skills, version drift",
    )
    doctor_parser.add_argument(
        "--settings",
        default=None,
        metavar="PATH",
        help="settings.json path (default: ~/.claude/settings.json)",
    )
    doctor_parser.add_argument(
        "--skills-dir",
        default=None,
        metavar="DIR",
        help="Skills target directory (default: ~/.claude/skills/)",
    )
    doctor_parser.add_argument(
        "--no-pypi",
        action="store_true",
        help="Skip the PyPI version-drift check",
    )
    doctor_parser.add_argument(
        "--all",
        action="store_true",
        help="Show every check result, including OK and muted ones (default: un-muted problems)",
    )
    doctor_parser.add_argument(
        "--drift",
        action="store_true",
        help="Drift-monitor mode: print only un-muted WARN/FAIL, exit 1 if any",
    )
    doctor_mute = doctor_parser.add_mutually_exclusive_group()
    doctor_mute.add_argument(
        "--mute",
        metavar="NAME",
        default=None,
        help="Leave a check's problems out, everywhere or with --repo or --project for one only",
    )
    doctor_mute.add_argument(
        "--unmute",
        metavar="NAME",
        default=None,
        help="Un-mute a previously muted check; takes --repo and --project too",
    )
    doctor_scope = doctor_parser.add_mutually_exclusive_group()
    doctor_scope.add_argument(
        "--repo", metavar="repo:NAME|PATH", default=None,
        help="With --mute or --unmute: this repository only (for git:commit-hooks)",
    )
    doctor_scope.add_argument(
        "--project", metavar="project:NAME", default=None,
        help="With --mute or --unmute: this project only (for checks that report per project)",
    )
    doctor_parser.add_argument(
        "--list-mutes",
        action="store_true",
        help="List all mutes, as --unmute takes them",
    )
    doctor_parser.add_argument(
        "--mutes-file",
        metavar="PATH",
        default=None,
        help="Mute-store sessions.db path (default: ~/.local/share/claude/sessions.db, "
             "or $CCST_SESSIONS_DIR)",
    )
    doctor_parser.add_argument(
        "mode",
        nargs="?",
        choices=["drift"],
        default=None,
        help=argparse.SUPPRESS,
    )

    # ---- shell ----
    shell_parser = sub.add_parser("shell", help="Shell function management commands")
    shell_sub = shell_parser.add_subparsers(dest="verb", metavar="<verb>")
    shell_sub.required = True

    shell_install_parser = shell_sub.add_parser(
        "install",
        help="Write the ccl() wrapper function fragment to ~/.shellrc.d/ (dry run by default)",
    )
    shell_install_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes (default: dry run)",
    )
    shell_install_parser.add_argument(
        "--fragments-dir",
        action="append",
        metavar="PATH",
        help="Fragments dir to write into (may repeat; default: ~/.shellrc.d)",
    )

    shell_uninstall_parser = shell_sub.add_parser(
        "uninstall",
        help="Remove the ccl() fragment file from ~/.shellrc.d/ (dry run by default)",
    )
    shell_uninstall_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes (default: dry run)",
    )
    shell_uninstall_parser.add_argument(
        "--fragments-dir",
        action="append",
        metavar="PATH",
        help="Fragments dir to remove from (may repeat; default: ~/.shellrc.d)",
    )

    # ---- gate ----
    gate_parser = sub.add_parser("gate", help="The 8-digit confirmation gate")
    gate_sub = gate_parser.add_subparsers(dest="verb", metavar="<verb>")
    gate_sub.required = True
    gate_log_parser = gate_sub.add_parser("log", help="List the approvals that have been used, newest first")
    gate_log_parser.add_argument("--limit", type=int, default=20, metavar="N", help="Rows to show (default 20)")
    gate_log_kind = gate_log_parser.add_mutually_exclusive_group()
    gate_log_kind.add_argument("--answers", action="store_true",
                               help="List the approval service's answers instead (the gate checks their signatures)")
    gate_log_kind.add_argument("--asked", action="store_true",
                               help="List what the approval service was asked instead: session, summary and context")
    gate_log_parser.set_defaults(func=_cmd_gate_log)
    gate_offer_parser = gate_sub.add_parser(
        "offer", help="Print the message that asks the user to approve a call, before trying it. Runs nothing",
    )
    gate_offer_call = gate_offer_parser.add_mutually_exclusive_group(required=True)
    gate_offer_call.add_argument("--command", metavar="TEXT", help="The shell command, exactly as it will be run")
    gate_offer_call.add_argument("--call-file", metavar="FILE",
                                 help='A file holding {"tool_name": ..., "tool_input": {...}}, or - for standard input')
    gate_offer_parser.add_argument("--folder", metavar="DIR", help="The folder the call runs in (default: this one)")
    gate_wait_parser = gate_sub.add_parser(
        "wait", help="Ask the approval service about an offered code and wait up to 30 minutes for the answer",
    )
    gate_wait_parser.add_argument("code", metavar="CODE", help="The code in the offer just sent to the user")
    gate_wait_parser.add_argument(
        "--context", default="", metavar="TEXT",
        help="Why the calls are needed, in the session's words. Shown after the gate's own summary, as what the session says",
    )
    gate_verify_parser = gate_sub.add_parser(
        "verify", help="Check that every action on your required list is still blocked without a code",
    )
    gate_verify_parser.add_argument("--required", default=None, metavar="PATH",
                                    help="The required list (default: ~/.config/ccst/gate-required.json)")
    gate_verify_parser.add_argument("--if-configured", action="store_true",
                                    help="Succeed quietly when there is no required list")

    gate_sub.add_parser(
        "setup-phone", help="Set up approval of codes from your phone: asks, checks, shows the change, and sends a test request",
        description="Needs an approval service of your own, see docs/approve-from-your-phone.md. Writes ~/.claude/settings.json only after you say "
        "yes to the change, and keeps a copy. Runs only in a terminal that Claude Code did not start.",
    )
    gate_push_parser = gate_sub.add_parser(
        "pre-push", help="Run as a git pre-push hook: refuse an unapproved push by a session",
    )
    gate_push_parser.add_argument("remote", nargs="*", help="The remote name and address git passes")

    gate_sub.add_parser(
        "pre-commit", help="Run as a git pre-commit hook: refuse a session's commit on a protected branch",
    )
    for verb, text in (
        ("install-hooks", "Add the pre-commit, pre-merge-commit and pre-push git hooks to each repository directly under "
                          "CLAUDE_SESSION_TOOLS_REPO_ROOT and to your global hooks folder, where an existing commit hook gets the check"),
        ("uninstall-hooks", "Remove the git hooks, and the lines in existing ones, that install-hooks added"),
    ):
        git_hooks_parser = gate_sub.add_parser(verb, help=text)
        git_hooks_parser.add_argument("--apply", action="store_true", help="Write changes (default: dry run)")

    # ---- git-ignore ----
    git_ignore_parser = sub.add_parser("git-ignore", help="The block in your global git ignore file that names the files ccst makes")
    git_ignore_sub = git_ignore_parser.add_subparsers(dest="verb", metavar="<verb>")
    git_ignore_sub.required = True
    for verb, text in (
        ("install", "Add the block, or bring it up to date"),
        ("uninstall", "Remove the block and nothing else"),
    ):
        git_ignore_verb = git_ignore_sub.add_parser(verb, help=text)
        git_ignore_verb.add_argument("--apply", action="store_true", help="Write changes (default: dry run)")

    # ---- tf ----
    tf_parser = sub.add_parser("tf", help="Review and apply a saved Terraform plan")
    tf_sub = tf_parser.add_subparsers(dest="verb", metavar="<verb>")
    tf_sub.required = True
    tf_review_parser = tf_sub.add_parser(
        "review", help="Show what a saved plan destroys or replaces, and the command that applies it",
    )
    tf_review_parser.set_defaults(func=_cmd_tf_review)
    tf_apply_parser = tf_sub.add_parser(
        "apply", help="Apply a reviewed plan, only if it is unchanged", allow_abbrev=False,
    )
    tf_apply_parser.add_argument("--sha256", required=True, help="The plan file's digest from the review")
    for flag, what in (("--creates", "creates"), ("--updates", "updates in place")):
        tf_apply_parser.add_argument(flag, type=int, required=True, metavar="N",
                                     help=f"How many resources the plan {what}")
    for flag, what in (("--imports", "imports"), ("--moves", "moves")):
        tf_apply_parser.add_argument(flag, type=int, default=0, metavar="N",
                                     help=f"How many resources the plan {what}")
    for flag, what in (("--destroys", "destroys"), ("--replaces", "replaces"), ("--forgets", "stops managing")):
        tf_apply_parser.add_argument(flag, action="append", default=[], metavar="ADDRESS",
                                     help=f"An address the plan {what} (repeatable)")
    tf_apply_parser.set_defaults(func=_cmd_tf_apply)
    for tf_verb in (tf_review_parser, tf_apply_parser):
        tf_verb.add_argument("plan", help="The file written by terraform plan -out")
        tf_verb.add_argument("--chdir", metavar="DIR", help="Passed to terraform as -chdir")
        tf_verb.add_argument("--program", choices=("terraform", "tofu"), default="terraform")

    # ---- telemetry ----
    telemetry_parser = sub.add_parser("telemetry", help="Telemetry management commands")
    telemetry_sub = telemetry_parser.add_subparsers(dest="verb", metavar="<verb>")
    telemetry_sub.required = True

    telemetry_trim_parser = telemetry_sub.add_parser(
        "trim",
        help="Trim telemetry.db by size and/or age",
    )
    telemetry_trim_parser.add_argument(
        "--max-size",
        type=float,
        metavar="MB",
        help="Delete the oldest rows until the DB is under this size in MB (lossy)",
    )
    telemetry_trim_parser.add_argument(
        "--max-age-days",
        type=int,
        metavar="N",
        help="Delete rows older than N days",
    )
    telemetry_trim_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be done without making changes",
    )
    telemetry_trim_parser.add_argument(
        "--hooks-dir",
        default=None,
        metavar="DIR",
        help="telemetry.db directory (default: CCST_HOOKS_DIR or ~/.local/share/claude/)",
    )

    telemetry_query_parser = telemetry_sub.add_parser(
        "query",
        help="Query recent hook fires from telemetry.db's telemetry_events table",
    )
    telemetry_query_parser.add_argument(
        "--hook", default=None, metavar="NAME", help="Filter by exact hook name",
    )
    telemetry_query_parser.add_argument(
        "--decision", default=None, choices=telemetry_store.DECISIONS,
        help="Filter by decision",
    )
    telemetry_query_parser.add_argument(
        "--verdict", default=None, metavar="VERDICT",
        help="Filter by exact verdict text (e.g. safe, suspicious, dangerous)",
    )
    telemetry_query_parser.add_argument(
        "--since", default=None, metavar="DURATION",
        help="Only events at or after now-DURATION, e.g. 1h, 30m, 2d, 1w",
    )
    telemetry_query_parser.add_argument(
        "--limit", type=int, default=50, metavar="N", help="Max rows to print (default: 50)",
    )
    telemetry_query_parser.add_argument(
        "--detail", action="store_true",
        help="Also print each row's detail (for bash-hard-deny: trigger=<identifiers>)",
    )
    telemetry_query_parser.add_argument(
        "--hooks-dir", default=None, metavar="DIR",
        help="telemetry.db directory (default: CCST_HOOKS_DIR or ~/.local/share/claude/)",
    )

    telemetry_recover_parser = telemetry_sub.add_parser(
        "recover",
        help="Recover the Bash command behind bash-security-review or bash-hard-deny input hashes",
        description=(
            "For each hash (full, or a prefix of at least 8 hex characters; a sha256: "
            "prefix is accepted) print one tab-separated line: hash as given (normalised), "
            "status (command|session|ambiguous|unknown), full hash (command only), session "
            "uuid, <transcript>:<line>, command. A command is printed only when it "
            "re-hashes to the given hash. Searches the firing sessions' main and subagent "
            "transcripts. Requires CCST_FIRES_ACCESS=1."
        ),
    )
    telemetry_recover_parser.add_argument(
        "hashes", nargs="+", metavar="HASH", help="input_hash, full or a prefix of 8+ hex characters",
    )
    telemetry_recover_parser.add_argument(
        "--max-chars", type=_non_negative_int, default=command_recovery.DEFAULT_MAX_CHARS,
        metavar="N",
        help="Cut each escaped command to N characters, marking how many were cut "
             f"(default: {command_recovery.DEFAULT_MAX_CHARS}; 0 for no limit)",
    )
    telemetry_recover_parser.add_argument(
        "--scan-all", action="store_true",
        help="Search every transcript, not only those of sessions that fired the hash",
    )
    telemetry_recover_parser.add_argument(
        "--projects-dir", default=None, metavar="DIR",
        help="Transcript root (default: ~/.claude/projects)",
    )
    telemetry_recover_parser.add_argument(
        "--hooks-dir", default=None, metavar="DIR",
        help="telemetry.db directory (default: CCST_HOOKS_DIR or ~/.local/share/claude/)",
    )

    # ---- gc ----
    gc_parser = sub.add_parser("gc", help="Garbage-collection reports for per-session-uuid stores")
    gc_sub = gc_parser.add_subparsers(dest="verb", metavar="<verb>")
    gc_sub.required = True

    gc_report_parser = gc_sub.add_parser(
        "report",
        help=(
            "Report orphaned per-session-uuid entries across the scheduler, "
            "messaging, session-env, and sessions-index stores. Report-only "
            "— never deletes or modifies anything."
        ),
    )
    gc_report_parser.add_argument(
        "--projects-dir",
        default=None,
        metavar="PATH",
        help="Transcript projects directory (default: ~/.claude/projects/)",
    )
    gc_report_parser.add_argument(
        "--scheduler-dir",
        default=None,
        metavar="PATH",
        help="Scheduler directory holding ccsched.db (default: from CC_SCHEDULER_DIR or data_home())",
    )
    gc_report_parser.add_argument(
        "--messages-root",
        default=None,
        metavar="PATH",
        help="Messaging store directory holding ccmsg.db (default: from CCST_MESSAGES_ROOT or data_home())",
    )
    gc_report_parser.add_argument(
        "--session-env-dir",
        default=None,
        metavar="PATH",
        help="Session-env directory (default: ~/.claude/session-env/)",
    )
    gc_report_parser.add_argument(
        "--sessions-dir",
        default=None,
        metavar="PATH",
        help="Directory holding sessions.db (default: from CCST_SESSIONS_DIR or data_home())",
    )

    gc_prune_parser = gc_sub.add_parser(
        "prune",
        help=(
            "Delete the orphaned entries `gc report` finds. Dry run by default "
            "— pass --execute to actually delete."
        ),
    )
    gc_prune_parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually delete (default: dry-run report only, same output shape plus what would happen)",
    )
    gc_prune_parser.add_argument(
        "--min-age-hours",
        type=float,
        default=24.0,
        metavar="N",
        help="Exclude entries younger than this from deletion (default: 24)",
    )
    gc_prune_parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="STORE",
        # Kept as a literal list, not an import of session_gc.STORE_NAMES, to
        # preserve this module's lazy-import-inside-handler convention for
        # lib.session_gc (see _cmd_gc_report/_cmd_gc_prune) — parser
        # construction runs on every `ccst` invocation, handlers only on a
        # matching one. Update both if the 5 store names ever change.
        choices=[
            "scheduler-reconcile-markers",
            "scheduler-cursors",
            "messages-cursors",
            "session-env",
            "sessions-index",
        ],
        help="Restrict to one store (may repeat); default: all 5",
    )
    gc_prune_parser.add_argument(
        "--projects-dir",
        default=None,
        metavar="PATH",
        help="Transcript projects directory (default: ~/.claude/projects/)",
    )
    gc_prune_parser.add_argument(
        "--scheduler-dir",
        default=None,
        metavar="PATH",
        help="Scheduler directory holding ccsched.db (default: from CC_SCHEDULER_DIR or data_home())",
    )
    gc_prune_parser.add_argument(
        "--messages-root",
        default=None,
        metavar="PATH",
        help="Messaging store directory holding ccmsg.db (default: from CCST_MESSAGES_ROOT or data_home())",
    )
    gc_prune_parser.add_argument(
        "--session-env-dir",
        default=None,
        metavar="PATH",
        help="Session-env directory (default: ~/.claude/session-env/)",
    )
    gc_prune_parser.add_argument(
        "--sessions-dir",
        default=None,
        metavar="PATH",
        help="Directory holding sessions.db (default: from CCST_SESSIONS_DIR or data_home())",
    )

    gc_sweep_parser = gc_sub.add_parser(
        "sweep-session-env",
        help=(
            "Remove empty ~/.claude/session-env/<uuid>/ directories older than a cutoff "
            "(the harness leaves one per session, even for sessions that still exist). "
            "Dry-run unless --execute; never removes a directory with content."
        ),
    )
    gc_sweep_parser.add_argument(
        "--older-than-days",
        type=_non_negative_float,
        default=None,
        metavar="N",
        help="Only directories last modified more than N days ago (default: 30, from "
             "session_gc.DEFAULT_SWEEP_MIN_AGE_DAYS)",
    )
    gc_sweep_parser.add_argument(
        "--session-env-dir",
        default=None,
        metavar="PATH",
        help="Session-env directory (default: ~/.claude/session-env/)",
    )
    gc_sweep_parser.add_argument(
        "--execute", action="store_true", help="Remove the directories (default: dry run)"
    )

    # ---- projects ----
    projects_parser = sub.add_parser("projects", help="Your projects and repos, by the names that commands take")
    projects_sub = projects_parser.add_subparsers(dest="verb", metavar="<verb>")
    projects_sub.required = True
    projects_list_parser = projects_sub.add_parser(
        "list", help="List every project:<name> and repo:<name> with its folder (read-only)",
    )
    projects_list_parser.add_argument("--json", action="store_true", help="ref, kind, name, folder and has_store, for programs")

    # ---- upgrade ----
    upgrade_parser = sub.add_parser(
        "upgrade", help="Finish an upgrade: records, messages, the names in your files, jobs, task lists and a health check",
        description="Does what an upgrade from 6.x to 7.0.0 needs, in the right order, and says what is left. Safe to run again. "
        "In a terminal it asks before each change of your files, jobs and shared task lists, and keeps copies. --write-texts changes your "
        "instruction files without a question, and asks nothing else.",
    )
    upgrade_mode = upgrade_parser.add_mutually_exclusive_group()
    upgrade_mode.add_argument("--dry-run", action="store_true", help="Only show what would be done")
    upgrade_mode.add_argument("--write-texts", action="store_true", help="Change the names in your instruction files without asking")

    # ---- names ----
    names_parser = sub.add_parser("names", help="Get ready for 7.0.0, which refuses names without project: or repo:")
    names_sub = names_parser.add_subparsers(dest="verb", metavar="<verb>")
    names_sub.required = True
    names_sub.add_parser("check", help="List what is in the way of 7.0.0 and what its migration will change (read-only)")
    names_migrate_parser = names_sub.add_parser(
        "migrate", help="Move the records and messages of 6.x to the form of 7.0.0 (part of `ccst upgrade`)",
        description="Shows what would change, and changes nothing unless --write is given. ccst does this by itself when nothing is in the way.",
    )
    names_migrate_parser.add_argument("--write", action="store_true", help="Do it, after a backup")
    names_rollback_parser = names_sub.add_parser(
        "rollback", help="Put the records, messages and task lists back into the form of 6.x, before you install 6.26.1 again",
        description="Keeps everything recorded since the upgrade. Changes nothing unless --write is given.",
    )
    names_rollback_parser.add_argument("--write", action="store_true", help="Do it, after a backup")
    names_rewrite_parser = names_sub.add_parser(
        "rewrite", help="Put project: or repo: before the bare names in the CCST commands of your instruction files",
        description="Shows a diff and changes nothing unless --write is given. Names that are not certain are listed, not changed.",
    )
    names_rewrite_parser.add_argument(
        "files", nargs="*", metavar="FILE",
        help="Files to read instead of the CLAUDE.md files, prompts and skills of your projects, repos and home",
    )
    names_rewrite_mode = names_rewrite_parser.add_mutually_exclusive_group()
    names_rewrite_mode.add_argument("--write", action="store_true", help="Change the files, after saving a copy of each")
    names_rewrite_mode.add_argument("--undo", metavar="TIME", help="Put back what the run of that time changed")

    # ---- pdata ----
    pdata_parser = sub.add_parser("pdata", help="Per-project SQLite data store commands")
    pdata_sub = pdata_parser.add_subparsers(dest="verb", metavar="<verb>")
    pdata_sub.required = True

    pdata_add_parser = pdata_sub.add_parser("add", help="Insert a new record")
    pdata_add_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_add_parser.add_argument("--group", required=True, metavar="RECORD_GROUP")
    pdata_add_parser.add_argument("--content", required=True)
    pdata_add_parser.add_argument("--file", default=None, metavar="PATH",
                                   help="Relative sibling/source file path")
    pdata_add_parser.add_argument(
        "--created-at", type=int, default=None, metavar="EPOCH",
        help="Unix epoch seconds to backdate created_at/updated_at to (default: now); "
             "see spec §5.",
    )
    pdata_add_parser.add_argument(
        "--field", action="append", default=[], metavar="NAME=VALUE",
        help="Extension field assignment; may repeat. Field must already be registered via "
             "'ccst pdata schema add-field'. VALUE of the literal token 'null' sets SQL NULL "
             "rather than the string \"null\".",
    )

    pdata_schema_parser = pdata_sub.add_parser("schema", help="Schema discovery and evolution")
    pdata_schema_sub = pdata_schema_parser.add_subparsers(dest="subverb", metavar="<subverb>")
    pdata_schema_sub.required = True

    pdata_schema_add_field_parser = pdata_schema_sub.add_parser(
        "add-field",
        help="Add/describe an extension-table field (idempotent; re-run to edit its description)",
        description=(
            "Add an extension-table field, or edit an existing field's description. "
            "Idempotent: re-running this command against a field name that already exists "
            "updates its --description in place rather than erroring or duplicating the "
            "column - there is no separate 'edit-description' command, this is it. "
            "Re-running with a DIFFERENT --field TYPE than the field already has is "
            "rejected with an error; add-field never changes an existing column's type."
        ),
    )
    pdata_schema_add_field_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_schema_add_field_parser.add_argument("--group", required=True, metavar="RECORD_GROUP")
    pdata_schema_add_field_parser.add_argument(
        "--field", required=True, metavar="NAME:TYPE",
        help="e.g. sender:TEXT — TYPE is one of TEXT, INTEGER, REAL, BLOB",
    )
    pdata_schema_add_field_parser.add_argument("--description", default=None, metavar="TEXT")
    pdata_schema_add_field_parser.add_argument("--default", default=None, metavar="VALUE")

    pdata_schema_list_parser = pdata_schema_sub.add_parser(
        "list", help="List every record_group and whether it has an extension table",
    )
    pdata_schema_list_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_schema_list_parser.add_argument(
        "--format", choices=("table", "json", "csv"), default="table", help="Default: table",
    )

    pdata_schema_show_parser = pdata_schema_sub.add_parser(
        "show", help="Show base + extension columns for one record_group",
    )
    pdata_schema_show_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_schema_show_parser.add_argument("--group", required=True, metavar="RECORD_GROUP")
    pdata_schema_show_parser.add_argument(
        "--format", choices=("table", "json", "csv"), default="table", help="Default: table",
    )

    pdata_get_parser = pdata_sub.add_parser("get", help="Fetch a single record by id")
    pdata_get_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_get_parser.add_argument("--id", required=True, type=_record_id_arg, metavar="UUID")
    pdata_get_parser.add_argument("--include-deleted", action="store_true")
    pdata_get_parser.add_argument(
        "--format", choices=("table", "json", "csv"), default="table", help="Default: table",
    )

    pdata_list_parser = pdata_sub.add_parser("list", help="List records in one record_group")
    pdata_list_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_list_parser.add_argument("--group", required=True, metavar="RECORD_GROUP")
    pdata_list_parser.add_argument("--since", type=int, default=None, metavar="EPOCH")
    pdata_list_parser.add_argument("--until", type=int, default=None, metavar="EPOCH")
    _add_row_limit_arguments(pdata_list_parser)
    pdata_list_parser.add_argument("--include-deleted", action="store_true")
    pdata_list_parser.add_argument(
        "--format", choices=("table", "json", "csv"), default="table",
    )

    pdata_query_parser = pdata_sub.add_parser(
        "query", help="Query records with structured --where filters",
    )
    pdata_query_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_query_parser.add_argument("--group", required=True, metavar="RECORD_GROUP")
    pdata_query_parser.add_argument(
        "--where", action="append", default=[], metavar="'<field> <op> <value>'",
        help="May repeat; clauses are ANDed. op is one of = != < > <= >= LIKE. Field may be a base or extension field. The value may be wrapped in single or double quotes (optional); to match a value that itself starts and ends with a quote, wrap it once more, e.g. "'x'".",
    )
    _add_row_limit_arguments(pdata_query_parser)
    pdata_query_parser.add_argument("--include-deleted", action="store_true")
    pdata_query_parser.add_argument(
        "--format", choices=("table", "json", "csv"), default="table",
    )

    pdata_search_parser = pdata_sub.add_parser(
        "search",
        help="Find records by text, regex, --where and date range across groups (read-only)",
        description=(
            "Search one or more record groups of a project. Predicates are ANDed: --text or "
            "--regex (case-insensitive unless --case-sensitive; --not-text inverts), any "
            "--where clauses (same syntax as 'pdata query'), and --since/--until on "
            "--date-field. At least one predicate is required. Soft-deleted records are never "
            "returned. No match prints [] (json), a header row (csv) or 0 (--count-only), "
            "and exits 0; an invalid request exits 2."
        ),
        epilog=(
            "example: every note or letter mentioning alice since February, newest\n"
            "first, with 40 characters of context:\n"
            "  ccst pdata search --project project:example --group notes --group letters \\\n"
            "    --text alice --date-field created_at --since 2026-02-01 \\\n"
            "    --sort created_at --desc --select content --snippet 40"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pdata_search_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_search_parser.add_argument(
        "--group", required=True, action="append", metavar="RECORD_GROUP",
        help="Group to search; repeat to search several in one call (each row names its group)",
    )
    pdata_search_parser.add_argument(
        "--text", default=None, metavar="SUBSTRING", help="Match rows containing SUBSTRING",
    )
    pdata_search_parser.add_argument(
        "--regex", default=None, metavar="PATTERN",
        help="Match rows where the Python regular expression PATTERN finds a match",
    )
    pdata_search_parser.add_argument(
        "--case-sensitive", action="store_true", help="Match --text/--regex case-sensitively",
    )
    pdata_search_parser.add_argument(
        "--not-text", action="store_true",
        help="Invert --text/--regex: match rows where no searched field matches",
    )
    pdata_search_parser.add_argument(
        "--fields", default=None, metavar="F1,F2",
        help="Fields --text/--regex searches (default: content, file_path and every TEXT "
             "extension field). A group with none of the named fields has nothing to match, so "
             "--not-text returns all of its rows",
    )
    pdata_search_parser.add_argument(
        "--where", action="append", default=[], metavar="'<field> <op> <value>'",
        help="May repeat; same syntax and quote handling as 'ccst pdata query --where'",
    )
    pdata_search_parser.add_argument(
        "--date-field", default=None, metavar="NAME",
        help="Field --since/--until compare: a TEXT field holding ISO dates, or created_at, "
             "updated_at or a numeric field holding Unix epochs (compared in local time)",
    )
    pdata_search_parser.add_argument(
        "--since", default=None, metavar="yyyy-MM-dd", help="Keep rows on or after this date",
    )
    pdata_search_parser.add_argument(
        "--until", default=None, metavar="yyyy-MM-dd", help="Keep rows on or before this date",
    )
    pdata_search_parser.add_argument(
        "--format", choices=("json", "csv"), default="json", help="Output format (default: json)",
    )
    pdata_search_parser.add_argument(
        "--select", default=None, metavar="F1,F2",
        help="Output only these fields; id and record_group are always included",
    )
    pdata_search_parser.add_argument(
        "--snippet", type=int, default=None, metavar="N",
        help="Show searched fields as the first match with N characters either side ('...' "
             "marks a cut)",
    )
    pdata_search_parser.add_argument(
        "--sort", default=None, metavar="FIELD", help="Order rows by FIELD (default: group "
        "order, then created_at)",
    )
    pdata_search_parser.add_argument("--desc", action="store_true", help="Sort descending")
    pdata_search_parser.add_argument("--limit", type=int, default=None, metavar="N")
    pdata_search_parser.add_argument(
        "--count-only", action="store_true", help="Print only the number of matching records",
    )

    pdata_update_parser = pdata_sub.add_parser("update", help="Update a record (version-checked)")
    pdata_update_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_update_parser.add_argument("--id", required=True, type=_record_id_arg, metavar="UUID")
    pdata_update_parser.add_argument("--version", required=True, type=int, dest="version",
                                      metavar="EXPECTED_VERSION")
    pdata_update_parser.add_argument(
        "--content", default=None,
        help="New content. Omit to leave content unchanged (at least one of --content, "
             "--file, --field is required). Never re-derived from --field - if a record's "
             "content is meant to mirror its fields, pass a matching --content on every "
             "--field update yourself.",
    )
    pdata_update_parser.add_argument(
        "--file", default=None, metavar="PATH",
        help="New relative file path. Omit to leave the existing file_path unchanged.",
    )
    pdata_update_parser.add_argument(
        "--field", action="append", default=[], metavar="NAME=VALUE",
        help="Extension field assignment; may repeat. Never updates content (see --content). "
             "VALUE of the literal token 'null' sets SQL NULL rather than the string \"null\".",
    )
    pdata_update_parser.add_argument(
        "--format", choices=("table", "json"), default="table",
        help="Format used only for the conflict diff on a version mismatch",
    )

    pdata_delete_parser = pdata_sub.add_parser("delete", help="Soft-delete a record (version-checked)")
    pdata_delete_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_delete_parser.add_argument("--id", required=True, type=_record_id_arg, metavar="UUID")
    pdata_delete_parser.add_argument("--version", required=True, type=int,
                                      metavar="EXPECTED_VERSION")

    pdata_restore_parser = pdata_sub.add_parser("restore", help="Clear a soft-delete")
    pdata_restore_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_restore_parser.add_argument("--id", required=True, type=_record_id_arg, metavar="UUID")

    pdata_init_parser = pdata_sub.add_parser(
        "init", help="Initialize/migrate a project's data store (spec §7)"
    )
    pdata_init_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_init_parser.add_argument(
        "--rehearse", default=None, metavar="PATH",
        help="Run against a copy at PATH instead of the live project (spec §7.1 step 0)",
    )
    pdata_init_parser.add_argument(
        "--write", action="store_true",
        help=(
            "Perform the write/verify/backup/cutover phase (default: dry-run only). "
            "Streams progress to stdout and also writes it to "
            "<project>/ccst-pdata-init-write.log"
        ),
    )
    pdata_init_parser.add_argument(
        "--leave-no-pointer-files", action="store_true",
        help=(
            "By default, --write leaves a Markdown pointer file at each migrated entry's "
            "original path (record_group, schema, an example query command). Pass this "
            "flag to suppress that and leave nothing behind at the original path."
        ),
    )

    pdata_reorganize_parser = pdata_sub.add_parser(
        "reorganize", help="Split a flat folder into a nested (by-year or by-year-month) structure"
    )
    pdata_reorganize_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_reorganize_parser.add_argument("--folder", required=True, metavar="RELATIVE_PATH")
    pdata_reorganize_parser.add_argument(
        "--strategy", required=True, choices=("by-year", "by-year-month"),
    )
    pdata_reorganize_parser.add_argument(
        "--write", action="store_true",
        help="Perform the move and update matching pdata records (default: dry-run only)",
    )

    pdata_rename_group_parser = pdata_sub.add_parser(
        "rename-group", help="Rename a record_group in place (records, record_group_fields, "
                              "its ext table, and any matching manifest entries). "
                              "--write first backs up the database and the manifest only"
    )
    pdata_rename_group_parser.add_argument("--project", required=True, metavar="project:NAME")
    pdata_rename_group_parser.add_argument("--from", dest="from_", required=True, metavar="OLD")
    pdata_rename_group_parser.add_argument("--to", required=True, metavar="NEW")
    from cc_session_tools.lib.pdata.init_paths import PROPOSAL_FILENAME as _proposal_filename
    pdata_rename_group_parser.add_argument(
        "--write", action="store_true",
        help=f"Perform the rename and update {_proposal_filename} (default: dry-run only)",
    )

    pdata_reconcile_parser = pdata_sub.add_parser(
        "reconcile-session-output",
        help="Backfill the session-output index from cc-sessions/*/out/ on disk (idempotent)",
    )
    pdata_reconcile_target = pdata_reconcile_parser.add_mutually_exclusive_group(required=True)
    pdata_reconcile_target.add_argument("--project", metavar="project:NAME")
    pdata_reconcile_target.add_argument("--all-projects", action="store_true")
    pdata_reconcile_parser.add_argument(
        "--dry-run", action="store_true",
        help="Report what would be registered without writing anything",
    )
    pdata_reconcile_parser.add_argument(
        "--schema-only", action="store_true",
        help="Bootstrap the session-output schema/index for --project and exit "
             "(no file scan or registration)",
    )

    pdata_migrate_uuid_parser = pdata_sub.add_parser(
        "migrate-uuid",
        help="Convert format 3 (integer id) databases to format 4 (UUID ids). Dry run by "
             "default; run from a plain terminal with no `claude` session running",
    )
    migrate_uuid_target = pdata_migrate_uuid_parser.add_mutually_exclusive_group(required=True)
    migrate_uuid_target.add_argument("--project", metavar="project:NAME")
    migrate_uuid_target.add_argument(
        "--all-projects", action="store_true",
        help="Migrate every project with a .db under project-db/projects/",
    )
    migrate_uuid_mode = pdata_migrate_uuid_parser.add_mutually_exclusive_group()
    migrate_uuid_mode.add_argument(
        "--dry-run", action="store_true",
        help="Print the plan and every precondition without changing anything (the default)",
    )
    migrate_uuid_mode.add_argument(
        "--write", action="store_true",
        help="Back up, migrate, verify, record the marker and publish the format 4 dump",
    )

    pdata_sub.add_parser(
        "migration-notice",
        help="Print the migrate-uuid dry run and a framed banner when any project is still "
             "format 3; nothing otherwise (used by install-everything.sh; always exits 0)",
    )

    pdata_verify_parser = pdata_sub.add_parser(
        "verify", help="Run the integrity-check backstop (spec §6.3/§8.2)"
    )
    verify_target = pdata_verify_parser.add_mutually_exclusive_group(required=True)
    verify_target.add_argument("--project", metavar="project:NAME")
    verify_target.add_argument(
        "--all-projects", action="store_true",
        help="Verify every project with a .db under project-db/projects/",
    )
    pdata_verify_parser.add_argument(
        "--full", action="store_true",
        help="Rescan every row instead of only rows changed since the last run",
    )
    pdata_verify_parser.add_argument(
        "--verbose", action="store_true",
        help="With --all-projects, print the full per-project listing instead of "
             "the default one-line summary (--project always prints full detail)",
    )

    pdata_readiness_parser = pdata_sub.add_parser(
        "readiness-scan",
        help="Scan a project's CSVs for pdata-migration blockers (read-only)",
    )
    pdata_readiness_parser.add_argument("--project", metavar="project:NAME", required=True)
    pdata_readiness_parser.add_argument(
        "--format", choices=("markdown", "json"), default="markdown",
        help="Output format (default: markdown)",
    )
    pdata_readiness_parser.add_argument(
        "--path", metavar="PREFIX", default=None,
        help="Only scan CSVs whose project-relative path starts with PREFIX",
    )
    pdata_readiness_parser.add_argument(
        "--findings-only", action="store_true",
        help="Omit the per-file inventory from the Markdown report",
    )

    pdata_dump_parser = pdata_sub.add_parser(
        "dump", help="Publish the current local DB state to .pdata-db-dump/v4/latest.sql"
    )
    dump_target = pdata_dump_parser.add_mutually_exclusive_group(required=True)
    dump_target.add_argument("--project", metavar="project:NAME")
    dump_target.add_argument(
        "--all-projects", action="store_true",
        help="Dump every project with a .db under project-db/projects/",
    )
    pdata_dump_parser.add_argument(
        "--force", action="store_true",
        help="Publish even if this would overwrite an unresolved fork, or a dump that's "
             "ahead of local (the checksum-invalid-dump recovery path)",
    )

    pdata_rehydrate_parser = pdata_sub.add_parser(
        "rehydrate", help="Fast-forward the local DB from the published dump, if it's ahead"
    )
    rehydrate_target = pdata_rehydrate_parser.add_mutually_exclusive_group(required=True)
    rehydrate_target.add_argument("--project", metavar="project:NAME")
    rehydrate_target.add_argument(
        "--all-projects", action="store_true",
        help="Rehydrate every project with a .db under project-db/projects/",
    )
    pdata_rehydrate_parser.add_argument(
        "--force", action="store_true",
        help="Fast-forward even over a local revision the dump doesn't dominate",
    )

    pdata_resolve_parser = pdata_sub.add_parser(
        "resolve",
        help="Diagnose (default) or apply per-record local/dump choices for a "
             "cross-machine fork",
    )
    resolve_target = pdata_resolve_parser.add_mutually_exclusive_group(required=True)
    resolve_target.add_argument("--project", metavar="project:NAME")
    resolve_target.add_argument(
        "--all-projects", action="store_true",
        help="Diagnose every project with a .db under project-db/projects/ (diagnostic mode only - "
             "--choice requires --project)",
    )
    pdata_resolve_parser.add_argument(
        "--choice", action="append", default=[], metavar="UUID=local|dump",
        help="Apply a per-record resolution; may repeat. Requires --project. Without any "
             "--choice, resolve runs in diagnostic (dry-run) mode and prints the diff.",
    )

    pdata_sync_check_parser = pdata_sub.add_parser(
        "sync-check",
        help="Rehydrate-check then (only if no rehydrate happened) dump-check - the unattended "
             "trigger behind the hourly pdata-sync-hourly ccsched job",
    )
    sync_check_target = pdata_sync_check_parser.add_mutually_exclusive_group(required=True)
    sync_check_target.add_argument("--project", metavar="project:NAME")
    sync_check_target.add_argument(
        "--all-projects", action="store_true",
        help="Sync-check every project with a .db under project-db/projects/",
    )
    # Deliberately no --force. This is the automatic, repeating trigger: overriding a fork or a
    # checksum failure is a decision a human makes with `ccst pdata dump/rehydrate --force`,
    # never one an hourly cron job makes on their behalf.

    from cc_session_tools.lib.pdata.output_help import add_output_help
    add_output_help(pdata_sub)

    # ---- update-check ----
    update_check_parser = sub.add_parser(
        "update-check", help="State of the up-to-date check that ordinary commands run"
    )
    update_check_sub = update_check_parser.add_subparsers(dest="verb", metavar="<verb>")
    update_check_sub.required = True
    update_check_status_parser = update_check_sub.add_parser(
        "status", help="Show whether the check is on, the latest known version and the timings"
    )
    update_check_status_parser.add_argument(
        "--refresh", action="store_true", help="Look up PyPI now and store the result"
    )

    # ---- models ----
    models_parser = sub.add_parser(
        "models", help="Models the select-agent-model skill was reviewed for, and whether newer ones are out"
    )
    models_sub = models_parser.add_subparsers(dest="verb", metavar="<verb>")
    models_sub.required = True
    models_sub.add_parser("status", help="Show the reviewed models and date (no network)")
    models_sub.add_parser(
        "check",
        help="Compare them with the published list: exit 0 up to date, 3 needs a review, 4 could not check",
    )

    # ---- machine-identity ----
    machine_identity_parser = sub.add_parser(
        "machine-identity", help="This laptop's name, for pdata's cross-machine vector clock and `sessions list`"
    )
    machine_identity_sub = machine_identity_parser.add_subparsers(dest="verb", metavar="<verb>")
    machine_identity_sub.required = True

    machine_identity_sub.add_parser("show", help="Print the resolved machine id and its confirmed state")

    machine_identity_confirm_parser = machine_identity_sub.add_parser(
        "confirm", help="Store this laptop's confirmed machine id"
    )
    machine_identity_confirm_parser.add_argument("--name", required=True, metavar="NAME")

    # ---- pm ----
    pm_parser = sub.add_parser("pm", help="Project management records")
    pm_sub = pm_parser.add_subparsers(dest="verb", metavar="<verb>")
    pm_sub.required = True
    pm_due_parser = pm_sub.add_parser(
        "due",
        help="List overdue and soon-due deadlines and stale workstreams (read-only)",
        description="Read-only. Lists open deadlines records that are overdue or due within --days, "
        "and workstreams not checked recently. Exit 2: no store for --project. Exit 1: a store "
        "could not be read (the others are still listed).",
    )
    pm_due_target = pm_due_parser.add_mutually_exclusive_group(required=True)
    pm_due_target.add_argument("--project", metavar="project:NAME")
    pm_due_target.add_argument("--all-projects", action="store_true")
    pm_due_parser.add_argument(
        "--days", type=_days_ahead, default=14, help="Look-ahead window, 0 to 3650 (default 14)",
    )
    pm_due_parser.add_argument("--format", choices=("table", "json"), default="table")
    for verb, text in (
        ("adopt", "Make a project follow the record standard: register its fields and reject bad "
                  "writes from then on. Dry run unless --write"),
        ("unadopt", "Stop checking a project's records. Dry run unless --write"),
    ):
        pm_adopt_parser = pm_sub.add_parser(verb, help=text, description=text + ".")
        pm_adopt_parser.add_argument("--project", required=True, metavar="project:NAME")
        pm_adopt_parser.add_argument("--write", action="store_true")
    pm_overview_parser = pm_sub.add_parser(
        "overview", help="Open workstreams, next actions and due counts, for one project or all",
    )
    pm_overview_target = pm_overview_parser.add_mutually_exclusive_group(required=True)
    pm_overview_target.add_argument("--project", metavar="project:NAME")
    pm_overview_target.add_argument("--all-projects", action="store_true")
    pm_overview_parser.add_argument("--format", choices=("table", "json"), default="table")
    pm_link_parser = pm_sub.add_parser(
        "link", help="Tag a record id or project-relative file with a workstream (adopted projects)",
    )
    pm_link_parser.add_argument("--project", required=True, metavar="project:NAME")
    pm_link_parser.add_argument("--workstream", required=True, metavar="WS_ID")
    pm_link_parser.add_argument("--target", required=True, metavar="RECORD_ID_OR_PATH")
    pm_link_parser.add_argument("--remove", action="store_true")
    pm_show_parser = pm_sub.add_parser(
        "show", help="Everything on one workstream: open deadlines and actions, links and files",
    )
    pm_show_parser.add_argument("ws_id", metavar="WS_ID")
    pm_show_parser.add_argument("--project", required=True, metavar="project:NAME")
    pm_show_parser.add_argument("--format", choices=("table", "json"), default="table")
    pm_status_parser = pm_sub.add_parser(
        "status", help="Say whether a project follows the standard and list records that break it",
    )
    pm_status_target = pm_status_parser.add_mutually_exclusive_group(required=True)
    pm_status_target.add_argument("--project", metavar="project:NAME")
    pm_status_target.add_argument("--all-projects", action="store_true")

    # ---- sessions ----
    sessions_parser = sub.add_parser("sessions", help="sessions.db management commands")
    sessions_sub = sessions_parser.add_subparsers(dest="verb", metavar="<verb>")
    sessions_sub.required = True

    sessions_migrate_parser = sessions_sub.add_parser(
        "migrate",
        help=(
            "One-shot migration of the flat tag cache, activity sentinels, and "
            "cc-doctor-mutes.json into sessions.db. Non-destructive — never "
            "deletes old files automatically."
        ),
    )
    sessions_migrate_parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would be migrated without writing anything.",
    )
    sessions_migrate_parser.add_argument(
        "--sessions-db", default=None, metavar="PATH",
        help="Destination sessions.db path (default: from CCST_SESSIONS_DIR or "
             "~/.local/share/claude/sessions.db)",
    )
    sessions_migrate_parser.add_argument(
        "--tags-dir", default=None, metavar="PATH",
        help="Source flat tags dir (default: ~/.cache/claude/session-tags/)",
    )
    sessions_migrate_parser.add_argument(
        "--mutes-file", default=None, metavar="PATH",
        help="Source doctor-mutes JSON file (default: ~/.claude/cc-doctor-mutes.json)",
    )

    sessions_migrate_uuid_parser = sessions_sub.add_parser(
        "migrate-uuid",
        help=(
            "One-shot 3.0.0 schema migration: rebuilds the `sessions` table's primary key "
            "from (project_dir, basename) to (project_dir, basename, uuid) so Ctrl-L forks "
            "persist as distinct rows. Dry-run by default; back up first, and run from a "
            "plain terminal with no other `claude` session running."
        ),
    )
    sessions_migrate_uuid_mode = sessions_migrate_uuid_parser.add_mutually_exclusive_group()
    sessions_migrate_uuid_mode.add_argument(
        "--dry-run", action="store_true",
        help="Print what would be migrated without writing anything (this is the default).",
    )
    sessions_migrate_uuid_mode.add_argument(
        "--write", action="store_true",
        help="Perform the migration: back up sessions.db, then rebuild the table.",
    )
    sessions_migrate_uuid_parser.add_argument(
        "--sessions-db", default=None, metavar="PATH",
        help="sessions.db path override (default: from CCST_SESSIONS_DIR)",
    )

    sessions_list_parser = sessions_sub.add_parser(
        "list",
        help="List all sessions recorded in sessions.db (debug/inspection).",
    )
    sessions_list_parser.add_argument(
        "--sessions-db", default=None, metavar="PATH",
        help="sessions.db path override (default: from CCST_SESSIONS_DIR)",
    )
    sessions_list_parser.add_argument(
        "--json", action="store_true",
        help="Output as a JSON array instead of a formatted table.",
    )

    sessions_backfill_parser = sessions_sub.add_parser(
        "backfill",
        help=(
            "Import cc-sessions/ folders that have no sessions.db row (older sessions, or "
            "ones synced in from another machine) so ccs/ccl --global can find them. The "
            "transcript uuid comes from the transcript whose custom-title names the session. "
            "Existing rows are never changed. Dry-run by default."
        ),
    )
    sessions_backfill_parser.add_argument(
        "--execute", action="store_true",
        help="Write the rows (default: dry-run, print what would be imported).",
    )
    sessions_backfill_parser.add_argument(
        "--since", type=_yyyymmdd, default=None, metavar="YYYYMMDD",
        help="Only folders starting on or after this date.",
    )
    sessions_backfill_parser.add_argument(
        "--before", type=_yyyymmdd, default=None, metavar="YYYYMMDD",
        help="Only folders starting before this date.",
    )
    sessions_backfill_parser.add_argument(
        "--sessions-db", default=None, metavar="PATH",
        help="sessions.db path override (default: from CCST_SESSIONS_DIR)",
    )

    # ---- migrate ----
    migrate_parser = sub.add_parser("migrate", help="One-shot data-store migrations")
    migrate_sub = migrate_parser.add_subparsers(dest="verb", metavar="<verb>")
    migrate_sub.required = True
    m_ccsched = migrate_sub.add_parser(
        "ccsched",
        help="Migrate ccsched flat-file stores into ccsched.db (non-destructive)")
    m_ccsched.add_argument("--old-dir", default=None, metavar="PATH")
    m_ccsched.add_argument("--backup-dir", default=None, metavar="PATH")
    m_ccsched.add_argument("--dry-run", action="store_true")
    m_ccmsg = migrate_sub.add_parser(
        "ccmsg",
        help="Migrate the flat-file message store into ccmsg.db (non-destructive)")
    m_ccmsg.add_argument("--old-root", default=None, metavar="PATH")
    m_ccmsg.add_argument("--backup-dir", default=None, metavar="PATH")
    m_ccmsg.add_argument("--dry-run", action="store_true")
    m_telemetry = migrate_sub.add_parser(
        "telemetry",
        help="Migrate fires.jsonl (+ rotated slots) into telemetry.db (non-destructive)")
    m_telemetry.add_argument("--source-dir", default=None, metavar="PATH")
    m_telemetry.add_argument("--dest-dir", default=None, metavar="PATH")
    m_telemetry.add_argument("--dry-run", action="store_true")
    m_all = migrate_sub.add_parser(
        "all",
        help="Run every one-shot data-store migration (sessions, ccmsg, ccsched, "
             "telemetry) in sequence. Run from a plain terminal, not inside a "
             "Claude Code session.")
    m_all.add_argument("--dry-run", action="store_true")

    # ---- repair ----
    repair_parser = sub.add_parser("repair", help="Repair known sessions.db/store corruption")
    repair_sub = repair_parser.add_subparsers(dest="verb", metavar="<verb>")
    repair_sub.required = True
    r_sessions = repair_sub.add_parser(
        "sessions",
        help=(
            "Fix sessions.db rows whose project_dir is not an absolute path (invisible "
            "to `ccl`/`ccs --global`) by re-resolving them from on-disk cc-sessions/ "
            "directories. Dry-run by default."
        ),
    )
    r_sessions_mode = r_sessions.add_mutually_exclusive_group()
    r_sessions_mode.add_argument(
        "--execute", action="store_true",
        help="Apply the repair (default: dry-run, print what would change).",
    )
    r_sessions_mode.add_argument(
        "--dry-run", action="store_true",
        help="Print what would change without writing (this is the default).",
    )
    r_sessions.add_argument(
        "--sessions-db", default=None, metavar="PATH",
        help="sessions.db path override (default: from CCST_SESSIONS_DIR)",
    )
    r_sessions.add_argument(
        "--uuid", action="store_true",
        help=(
            "Operate on sessions_migration_ambiguous rows (left by `ccst sessions "
            "migrate-uuid` for a basename with no resolvable transcript) instead of "
            "non-absolute project_dir rows. Dry-run lists them; --execute re-attempts "
            "resolving each from its transcripts now."
        ),
    )
    r_sessions.add_argument(
        "--forget", nargs=2, metavar=("PROJECT_DIR", "BASENAME"), default=None,
        help="With --uuid: discard one ambiguous row outright instead of re-resolving it.",
    )

    # ---- ccsched-jobs ----
    ccsched_jobs_parser = sub.add_parser(
        "ccsched-jobs", help="Provision CCST-bundled ccsched jobs",
    )
    ccsched_jobs_sub = ccsched_jobs_parser.add_subparsers(dest="verb", metavar="<verb>")
    ccsched_jobs_sub.required = True
    ccsched_jobs_install_parser = ccsched_jobs_sub.add_parser(
        "install", help="Register bundled jobs not already present (dry run by default)",
    )
    ccsched_jobs_install_parser.add_argument(
        "--apply", action="store_true", help="Register jobs (default: dry run)",
    )
    ccsched_jobs_install_parser.add_argument(
        "--reinstall", action="append", metavar="JOB_ID", default=[],
        help="Bring back a bundled job you previously removed with 'ccsched remove' "
             "(repeatable). Without this, a deleted bundled job is reported but never "
             "silently re-added.",
    )

    # ---- claude-md ----
    cmd_parser = sub.add_parser("claude-md", help="Manage the global CLAUDE.md's managed sections")
    cmd_sub = cmd_parser.add_subparsers(dest="verb", metavar="<verb>")
    cmd_sub.required = True
    cmd_install = cmd_sub.add_parser("install", help="Add/update managed section(s) (dry run by default)")
    cmd_install.add_argument("--target", default=None, metavar="PATH",
                             help="CLAUDE.md path (default: ~/.claude/CLAUDE.md)")
    cmd_install.add_argument(
        "--section", action="append", choices=CLAUDE_MD_SECTION_IDS, metavar="ID",
        help=f"Section to install, repeatable: {', '.join(CLAUDE_MD_SECTION_IDS)} "
             f"(default: all; {', '.join(CLAUDE_MD_OPTIONAL_SECTIONS)} only where it is already installed)",
    )
    cmd_install.add_argument("--apply", action="store_true", help="Write changes (default: dry run)")
    cmd_uninstall = cmd_sub.add_parser("uninstall", help="Remove managed section(s) (dry run by default)")
    cmd_uninstall.add_argument("--target", default=None, metavar="PATH",
                               help="CLAUDE.md path (default: ~/.claude/CLAUDE.md)")
    cmd_uninstall.add_argument(
        "--section", action="append", choices=CLAUDE_MD_SECTION_IDS, metavar="ID",
        help=f"Section to uninstall, repeatable (default: all — {', '.join(CLAUDE_MD_SECTION_IDS)})",
    )
    cmd_uninstall.add_argument("--apply", action="store_true", help="Write changes (default: dry run)")
    cmd_backups = cmd_sub.add_parser(
        "backups", help="List or read blocks saved before a hand-edited section was overwritten",
    )
    backups_sub = cmd_backups.add_subparsers(dest="backups_verb", metavar="<verb>")
    backups_sub.required = True
    backups_sub.add_parser("list", help="List saved blocks: id, time, file, section")
    backups_show = backups_sub.add_parser("show", help="Print a saved block's text")
    backups_show.add_argument("id", type=int, help="Backup id from `backups list`")

    # ---- install-everything ----
    ie_parser = sub.add_parser(
        "install-everything",
        help=(
            "Run all install steps (skills, hooks, shell, claude-md, scheduled jobs) then "
            "health-check. Dry run by default; pass --apply to write changes. ccst runs "
            "this for you automatically after an upgrade — use it directly to preview the "
            "changes, to pass per-category target overrides, or to see why an automatic "
            "sync failed."
        ),
    )
    ie_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes (default: dry run)",
    )
    ie_parser.add_argument(
        "--no-pypi",
        action="store_true",
        help="Skip the PyPI version-drift check in the final health-check",
    )
    ie_parser.add_argument(
        "--skills-target",
        metavar="PATH",
        help="Override the skills install target (default: ~/.claude/skills)",
    )
    ie_parser.add_argument(
        "--hooks-target",
        metavar="PATH",
        help="Override the hooks settings.json target (default: ~/.claude/settings.json)",
    )
    ie_parser.add_argument(
        "--fragments-dir",
        metavar="PATH",
        help="Override the shell fragments dir for the ccl() install (default: ~/.shellrc.d)",
    )
    ie_parser.add_argument(
        "--claude-md-target",
        metavar="PATH",
        help="Override the global CLAUDE.md target (default: ~/.claude/CLAUDE.md)",
    )

    # ---- self-improvement ----
    si_parser = sub.add_parser(
        "self-improvement",
        help="Configuration self-improvement loop: signals, headless review, nudge, status",
        description=(
            "The configuration self-improvement loop. State lives in "
            "~/.local/share/claude/self-improvement/ (signals.env, reviews.log, "
            "drift-push-count, last-nudge, last-escalation, last-auto-review). The SessionStart "
            "nudge is the hook `ccst hooks run self-improvement-nudge`. The interactive review "
            "is the bundled skill: /review-session-and-improve-claude-setup periodic."
        ),
    )
    si_sub = si_parser.add_subparsers(dest="verb", metavar="<verb>")
    si_sub.required = True
    si_collect = si_sub.add_parser(
        "collect-signals",
        help="Write the counts-only signal snapshot and print one summary line (no model call)",
        description=(
            "Count backlog Inbox lines and open entries, ccmsg messages unclaimed for 14+ days, "
            "hook denies in 7 days, the drift push count and open reliability rows; compute "
            "loop and auto-review health; write signals.env; on a FAIL send at most one "
            "Telegram message per 7 days."
        ),
    )
    si_collect.add_argument(
        "--no-escalate", action="store_true",
        help="Never send the FAIL Telegram message (also: SELF_IMPROVEMENT_NO_ESCALATE=1)",
    )
    si_review = si_sub.add_parser(
        "auto-review",
        help="One headless, proposal-only review (at most one paying run per 7 days)",
        description=(
            "Run one `claude -p` call (sonnet, no tools, --max-budget-usd 0.50) over a digest "
            "of the signals, backlog, hook denies and recent session extracts, and append "
            "validated proposal lines to the backlog Inbox. Uses only the Claude Code "
            "subscription login: API-key and third-party provider variables are removed, and "
            "the run fails (logged, cost 0) when no subscription login is available. Its cost "
            "counts against your subscription usage. Never edits configuration. Until "
            "`ccst self-improvement init` has created the backlog it only logs `skipped`."
        ),
    )
    si_review.add_argument(
        "--force", action="store_true",
        help="Ignore the one-run-per-7-days limit (manual testing only)",
    )
    si_sub.add_parser(
        "nudge",
        help="Print the session-start nudge if a review is due (does not record a nudge)",
    )
    si_sub.add_parser(
        "status",
        help="Print whether the loop is set up, the snapshot, last reviews and headless cost",
    )
    si_sub.add_parser(
        "init",
        help="Set up the loop: create ~/.claude/self-improvement-backlog.md (never overwrites)",
        description=(
            "Create ~/.claude/self-improvement-backlog.md with empty `## Inbox` and `## Entries` "
            "sections. Until it exists with an Inbox, the bundled weekly jobs make no model call "
            "and send nothing, and the nudge stays silent. An existing file is never changed; "
            "exits 1 when it has no `## Inbox` line."
        ),
    )

    si_record = si_sub.add_parser(
        "record-review",
        help="Record a completed interactive review (mode B or C) in reviews.log",
        description=(
            "Append one interactive review line to reviews.log. The "
            "review-session-and-improve-claude-setup skill runs this at the end of every "
            "Mode B (session) or Mode C (periodic) review, including one with nothing "
            "actionable; it resets the days since the last review."
        ),
    )
    si_record.add_argument("--mode", required=True, choices=["B", "C"],
                           help="B: one session reviewed; C: periodic review")
    for flag, what in (
        ("--findings", "findings logged to the backlog (new entries plus recurrences)"),
        ("--applied", "approved changes applied"),
        ("--deferred", "rows deferred or rejected at the checkpoint"),
    ):
        si_record.add_argument(flag, required=True, type=_non_negative_int, metavar="N", help=what)

    # ---- context-override ----
    p_context_override = sub.add_parser(
        "context-override",
        help="Toggle the /context-override flag for the current session.",
    )
    p_context_override.add_argument(
        "action", nargs="?", default="on", choices=["on", "off", "status"]
    )

    # ---- move-session ----
    # Listed here for the help output only: main() forwards `ccst move-session
    # ...` to the bundled script before argparse runs (see _cmd_move_session).
    sub.add_parser(
        "move-session",
        add_help=False,
        help="Move and/or rename a Claude Code session (the move-session skill's script; "
        "`ccst move-session --help` for its options)",
    )

    # Listed here for the help output only: main() forwards `ccst orch ...` to
    # the same code as `ccp` before argparse runs (see _cmd_orch).
    sub.add_parser(
        ORCH_NOUN,
        add_help=False,
        help="Start a project's weekly orchestration session or an unattended run (same as `ccp`; "
        "`ccst orch --help` for its commands)",
    )

    return parser


MOVE_SESSION_NOUN = "move-session"
ORCH_NOUN = "orch"


def _cmd_orch(orch_args: list[str]) -> int:
    """Run ``ccp``'s code with ``orch_args`` unchanged (``ccst orch`` and ``ccp`` share one grammar,
    so ``ccst orch PROJECT`` has no verb to parse here). Dispatched before argparse, like
    move-session, and synced like any ordinary ccst command; ``ccp`` itself does not sync, as
    ``ccd`` and ``ccr`` do not."""
    from cc_session_tools.cli import ccp
    from cc_session_tools.lib import install_sync

    sync = functools.partial(install_sync.ensure_synced, noun=ORCH_NOUN, verb=None, installed_version=__version__)
    return ccp.run(orch_args, prog="ccst orch", sync=sync)


def _cmd_move_session(script_args: list[str]) -> int:
    """Run the bundled move-session script with ``script_args`` unchanged,
    under this interpreter (the one that has claude-code-session-tools installed), and
    return its exit code.

    Dispatched before argparse because the script owns its own command line:
    a subparser could not forward a call whose first argument is an option
    (every real call starts with --src-session), and ``--help`` would print
    ccst's help instead of the script's. A subprocess keeps the script's
    sys.argv, argparse prog and module state its own. A script killed by a
    signal exits 128 plus the signal number.

    Not exempt from install auto-sync, like any ordinary ccst command.
    """
    from cc_session_tools.lib import install_sync

    install_sync.ensure_synced(
        noun=MOVE_SESSION_NOUN, verb=None, installed_version=__version__
    )
    script = _discover_source_dir() / "move-session" / "scripts" / "move_session.py"
    returncode = subprocess.run([sys.executable, str(script), *script_args]).returncode
    # A child killed by signal n reports -n; the shell convention is 128 + n.
    return 128 - returncode if returncode < 0 else returncode


def main() -> None:
    if sys.argv[1:2] == [MOVE_SESSION_NOUN]:
        sys.exit(_cmd_move_session(sys.argv[2:]))
    if sys.argv[1:2] == [ORCH_NOUN]:
        sys.exit(_cmd_orch(sys.argv[2:]))

    parser = _build_parser()
    args = parser.parse_args()

    if args.noun is None:
        parser.print_help(sys.stderr)
        sys.exit(1)

    from cc_session_tools.lib import install_sync, update_check
    from cc_session_tools.lib.refs import BadName

    try:
        _read_refs(args)
    except BadName as exc:
        label = f"ccst pm {args.verb}" if args.noun == "pm" else f"ccst {args.noun}"
        print(f"{label}: {exc}", file=sys.stderr)
        sys.exit(2)

    # Bring ~/.claude's registration into line with the installed version
    # before dispatching. What goes stale on an upgrade is registration, not
    # code: skills symlinks and `ccst hooks run`'s dynamic import both resolve
    # into the uv tools path that --reinstall reuses in place, but a hook or
    # skill added in a newer version isn't wired into settings.json /
    # ~/.claude/skills until install-everything runs, so it silently never
    # fires. Wheels have no post-install hook, so the first ccst process after
    # an upgrade is the earliest possible moment.
    #
    # Cost on a carrier invocation is one readonly SQLite open/read/close,
    # 0.56 ms against a 94 ms bare process start. `ccst hooks run <verb>` is
    # exempt and doesn't pay even that - not for the per-call cost but for the
    # invocation count (every tool call in every open session) and because
    # rewriting settings.json from inside a hook Claude Code invoked from
    # settings.json is a race no atomic write makes tidy. See
    # install_sync.is_auto_sync_exempt for the full exempt set.
    #
    # Placement is after parse_args and after the usage check on purpose: an
    # invalid command line still fails at argparse without triggering an
    # apply, --version/--help/bare ccst never trigger one, and a successful
    # apply is in place before the requested command runs.
    verb = getattr(args, "verb", None)
    if not getattr(args, "dry_run", False) or args.noun != "upgrade":
        install_sync.ensure_synced(noun=args.noun, verb=verb, installed_version=__version__)
    if args.noun != "upgrade" and not install_sync.is_auto_sync_exempt(noun=args.noun, verb=verb, opted_out=False):
        from cc_session_tools.lib import names_migration

        names_migration.automatic()

    # After the sync so a freshly applied install is in place; one cached read, never the
    # network (see lib/update_check). Skips hooks, doctor and the other exempt invocations.
    update_check.maybe_notify(
        noun=args.noun, verb=getattr(args, "verb", None), installed_version=__version__
    )

    if args.noun == "update-check":
        sys.exit(_cmd_update_check_status(args))

    if args.noun == "models":
        sys.exit(_cmd_models_status() if args.verb == "status" else _cmd_models_check())

    if args.noun == "hooks":
        if args.verb == "install":
            sys.exit(_cmd_hooks_install(args))
        if args.verb == "uninstall":
            sys.exit(_cmd_hooks_uninstall(args))
        if args.verb == "allowlist":
            sys.exit(_cmd_hooks_allowlist(args))
        if args.verb == "run":
            sys.exit(_cmd_hooks_run(args))

    if args.noun == "skills":
        if args.verb == "install":
            sys.exit(_cmd_skills_install(args))
        if args.verb == "uninstall":
            sys.exit(_cmd_skills_uninstall(args))

    if args.noun == "tf":
        sys.exit(args.func(args))

    if args.noun == "doctor":
        sys.exit(_cmd_doctor(args))

    if args.noun == "shell":
        if args.verb == "install":
            sys.exit(_cmd_shell_install(args))
        if args.verb == "uninstall":
            sys.exit(_cmd_shell_uninstall(args))

    if args.noun == "gate":
        if args.verb == "log":
            sys.exit(_cmd_gate_log(args))
        if args.verb == "offer":
            sys.exit(_cmd_gate_offer(args))
        if args.verb == "wait":
            sys.exit(_cmd_gate_wait(args))
        if args.verb == "verify":
            sys.exit(_cmd_gate_verify(args))
        if args.verb == "setup-phone":
            from cc_session_tools.lib import phone_setup

            sys.exit(phone_setup.main())
        if args.verb == "pre-push":
            sys.exit(_cmd_gate_pre_push(args))
        if args.verb == "pre-commit":
            sys.exit(_cmd_gate_pre_commit(args))
        if args.verb in ("install-hooks", "uninstall-hooks"):
            sys.exit(_cmd_gate_git_hooks(args))

    if args.noun == "git-ignore":
        sys.exit(_cmd_git_ignore(args))

    if args.noun == "telemetry":
        if args.verb == "trim":
            sys.exit(_cmd_telemetry_trim(args))
        if args.verb == "query":
            sys.exit(_cmd_telemetry_query(args))
        if args.verb == "recover":
            sys.exit(_cmd_telemetry_recover(args))

    if args.noun == "gc":
        if args.verb == "report":
            sys.exit(_cmd_gc_report(args))
        if args.verb == "prune":
            sys.exit(_cmd_gc_prune(args))
        if args.verb == "sweep-session-env":
            sys.exit(_cmd_gc_sweep_session_env(args))

    if args.noun == "projects":
        sys.exit(_cmd_projects_list(args))

    if args.noun == "names":
        if args.verb == "check":
            sys.exit(_cmd_names_check())
        if args.verb == "migrate":
            sys.exit(_cmd_names_migrate(args))
        if args.verb == "rollback":
            sys.exit(_cmd_names_rollback(args))
        sys.exit(_cmd_names_rewrite(args))

    if args.noun == "upgrade":
        sys.exit(_cmd_upgrade(args))

    if args.noun == "pm":
        sys.exit(_behind_the_move(_cmd_pm, args, f"ccst pm {args.verb}"))

    if args.noun == "pdata":
        # A scan of folders, before a project has any store.
        sys.exit(_cmd_pdata(args) if args.verb == "readiness-scan" else _behind_the_move(_cmd_pdata, args, f"ccst pdata {args.verb}"))

    if args.noun == "machine-identity":
        if args.verb == "show":
            sys.exit(_cmd_machine_identity_show(args))
        if args.verb == "confirm":
            sys.exit(_cmd_machine_identity_confirm(args))

    if args.noun == "sessions":
        if args.verb == "migrate":
            sys.exit(_cmd_sessions_migrate(args))
        if args.verb == "migrate-uuid":
            sys.exit(_cmd_sessions_migrate_uuid(args))
        if args.verb == "list":
            sys.exit(_cmd_sessions_list(args))
        if args.verb == "backfill":
            sys.exit(_cmd_sessions_backfill(args))

    if args.noun == "migrate":
        if args.verb == "ccsched":
            sys.exit(_cmd_migrate_ccsched(args))
        if args.verb == "ccmsg":
            sys.exit(_cmd_migrate_ccmsg(args))
        if args.verb == "telemetry":
            sys.exit(_cmd_migrate_telemetry(args))
        if args.verb == "all":
            sys.exit(_cmd_migrate_all(args))

    if args.noun == "repair":
        if args.verb == "sessions":
            sys.exit(_cmd_repair_sessions(args))

    if args.noun == "ccsched-jobs":
        if args.verb == "install":
            sys.exit(_cmd_ccsched_jobs_install(args))

    if args.noun == "claude-md":
        if args.verb == "install":
            sys.exit(_cmd_claude_md_install(args))
        if args.verb == "uninstall":
            sys.exit(_cmd_claude_md_uninstall(args))
        if args.verb == "backups":
            sys.exit(_cmd_claude_md_backups(args))

    if args.noun == "install-everything":
        sys.exit(_cmd_install_everything(args))

    if args.noun == "context-override":
        sys.exit(_cmd_context_override(args))

    if args.noun == "self-improvement":
        sys.exit(_cmd_self_improvement(args))


if __name__ == "__main__":
    main()
