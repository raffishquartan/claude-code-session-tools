"""Health-check logic for ``ccst doctor``.

Runs a suite of checks and returns a list of :class:`CheckResult` objects.
Each check has a status (OK / WARN / FAIL), a name, and a reason string.

The module is intentionally pure: no I/O side effects, all filesystem paths
are passed in (makes unit testing straightforward).
"""
from __future__ import annotations

import dataclasses
import importlib.metadata
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cc_session_tools import DISTRIBUTION_NAME
from cc_session_tools.lib import bun_tools, git_hooks, global_ignore, hooks_path, update_check
from cc_session_tools.lib import claude_md_offer
from cc_session_tools.lib.claude_md_install import (
    OPTIONAL_SECTIONS,
    MalformedBlockError,
    find_hand_edited_sections,
    missing_optional_sections,
)
from cc_session_tools.hooks_install import set_gate_failure_mode
from cc_session_tools.lib.confirm_gate_exceptions import SHELL_ACTIONS_ENV_VAR as GATE_SHELL_ACTIONS_ENV_VAR
from cc_session_tools.lib.confirm_gate_exceptions import (
    BRANCH_PUSHES_ENV_VAR as GATE_BRANCH_PUSHES_ENV_VAR,
)
from cc_session_tools.lib.confirm_gate_exceptions import parse_branch_pushes_free
from cc_session_tools.lib.confirm_gate_exceptions import parse_shell_kinds
from cc_session_tools.lib.confirm_gate_exceptions import ENV_VAR as GATE_EXCEPTIONS_ENV_VAR
from cc_session_tools.lib.confirm_gate_exceptions import (
    GATED_TOOLS_ENV_VAR,
    describe_rule,
    parse_exceptions,
    parse_gated_tools,
)
from cc_session_tools.lib.doctor_mutes import Scope, ScopeKind, mute_key
from cc_session_tools.lib.db import connect as _db_connect
from cc_session_tools.lib.db import migration_applied as _migration_applied
from cc_session_tools.lib.pdata import fixed_limits
from cc_session_tools.lib.pdata.dump import DUMP_ROOT_DIR_NAME
from cc_session_tools.lib.pdata.formats import FORMAT4_RELEASE
from cc_session_tools.lib.roots import can_list, child_folders, covering_entry
from cc_session_tools.lib.instruction_files import markdown_under
from cc_session_tools.lib.hook_registry import HOOK_VERBS, hook_name_from_command
from cc_session_tools.lib.pdata.init_paths import (
    LEGACY_PROPOSAL_FILENAME,
    MIGRATED_ARCHIVE_DIRNAME,
    MIGRATED_MANIFEST_FILENAME,
    PROPOSAL_FILENAME,
)
from cc_session_tools.lib.text_wrap import wrap_block
from cc_session_tools.lib.timefmt import format_utc, format_utc_epoch
from cc_session_tools.lib import approval_service
from cc_session_tools.lib.refs import KINDS, Ref, name_problem
from hooks import bash_security_review, remote_approval, review_policy

if TYPE_CHECKING:
    from cc_session_tools.lib.install_sync import FailedAttempt
    from cc_session_tools.lib.scheduler.bundled_jobs import BundledJob


class Status(str, Enum):
    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    reason: str
    # For a check that reports on repositories or projects: its name without either, and the one
    # this result is about. `--mute` takes both (lib/doctor_mutes.py).
    check: str | None = None
    scope: Scope | None = None

    def __str__(self) -> str:
        return f"[{self.status.value:<4}] {self.name}: {self.reason}"


# The two session-root env vars, in the order they're checked, mapped to an
# example value for the doctor WARN/FAIL hint. See README.md's "Configuration:
# where do your sessions live?" for what each root means.
_ROOT_ENV_EXAMPLES = {
    "CLAUDE_SESSION_TOOLS_REPO_ROOT": "$HOME/repos",
    "CLAUDE_SESSION_TOOLS_PROJ_ROOT": "$HOME/cc-claude-code",
}


# ---------- individual checks ----------

GIT_COMMIT_HOOKS_CHECK = "git:commit-hooks"
NAMES_NO_FOLDER_CHECK = "names:no-folder"
NAMES_CASE_CHECK = "names:case"
NAMES_TEXTS_CHECK = "names:stale-texts"
NAMES_MIGRATION_CHECK = "migration-to-7.0.0:names"
PDATA_FIXED_LIMIT_CHECK = "pdata-fixed-limit"
PDATA_INIT_PENDING_CHECK = "pdata-init:pending"
PDATA_PROJECTS_ROOT_CHECK = "pdata:projects-root"
PDATA_STORE_NAMES_CHECK = "pdata:store-names"
PDATA_VERIFY_CHECK = "pdata-verify"
PDATA_UUID_MIGRATION_CHECK = f"migration-to-{FORMAT4_RELEASE}:pdata-uuid"
PM_RECORDS_CHECK = "pm:records"

# The checks that can be muted for one repository or one project.
SCOPED_CHECKS: dict[ScopeKind, tuple[str, ...]] = {
    "repo": (GIT_COMMIT_HOOKS_CHECK,),
    "project": (
        NAMES_NO_FOLDER_CHECK, PDATA_FIXED_LIMIT_CHECK, PDATA_INIT_PENDING_CHECK, PDATA_PROJECTS_ROOT_CHECK,
        PDATA_UUID_MIGRATION_CHECK, PDATA_VERIFY_CHECK, PM_RECORDS_CHECK, NAMES_MIGRATION_CHECK,
    ),
}


def _project_result(check: str, project: Ref, status: Status, reason: str) -> CheckResult:
    return CheckResult(f"{check}:{project}", status, reason, check, Scope("project", project.name))


def _folder_result(check: str, folder: Path, status: Status, reason: str) -> CheckResult:
    """A result about the project of *folder*. One whose name no project can have is named as it is, and cannot be muted alone."""
    if name_problem(folder.name):
        return CheckResult(f"{check}:{folder.name}", status, reason, check)
    return _project_result(check, Ref("project", folder.name), status, reason)


def _project_folders(projects_roots: list[Path]) -> list[Path]:
    """Those that can be seen; check_pdata_projects_root names a root that cannot be read."""
    return [root / name for root in projects_roots for name in sorted(child_folders(root))]


def check_pdata_fixed_limits(
    *, claude_dir: Path, skills_dir: Path, projects_roots: list[Path],
) -> list[CheckResult]:
    """WARN for each instruction file or skill that hard-codes a `ccst pdata` --limit which will
    drop the newest records once the group outgrows it (lib/pdata/fixed_limits.py)."""
    shared = [claude_dir / "CLAUDE.md"]
    shared += markdown_under(claude_dir / "claude-md-specifics")
    shared += markdown_under(skills_dir)
    files: list[tuple[Path, Scope | None]] = [(path, None) for path in shared]
    for project in _project_folders(projects_roots):
        own = [project / "CLAUDE.md", project / ".claude" / "CLAUDE.md"]
        own += markdown_under(project / ".claude" / "skills")
        files += [(path, Scope("project", project.name)) for path in own]

    results: list[CheckResult] = []
    for path, scope in files:
        if not os.path.isfile(path):
            continue
        name = f"{PDATA_FIXED_LIMIT_CHECK}:{path}"
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            results.append(CheckResult(name, Status.WARN, f"cannot read: {exc}", PDATA_FIXED_LIMIT_CHECK, scope))
            continue
        lines = fixed_limits.find_lines(text)
        if lines:
            numbers = ", ".join(str(n) for n in lines)
            results.append(CheckResult(
                name=name, status=Status.WARN,
                reason=(
                    f"fixed `ccst pdata` --limit on line {numbers}: the newest records drop off "
                    "once the group outgrows it. Delete --limit, or use --newest N "
                    "(search: --sort created_at --desc)"
                ),
                check=PDATA_FIXED_LIMIT_CHECK, scope=scope,
            ))
    return results or [CheckResult(
        name=PDATA_FIXED_LIMIT_CHECK, status=Status.OK, reason="no fixed pdata --limit found",
    )]



def check_cli_on_path(cli_name: str) -> CheckResult:
    """Verify the named CLI is on PATH and reports a version."""
    if shutil.which(cli_name) is None:
        return CheckResult(
            name=f"PATH:{cli_name}",
            status=Status.FAIL,
            reason=f"{cli_name!r} not found on PATH",
        )
    try:
        result = subprocess.run(
            [cli_name, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return CheckResult(
                name=f"PATH:{cli_name}",
                status=Status.WARN,
                reason=f"{cli_name} --version exited {result.returncode}",
            )
        version_out = (result.stdout + result.stderr).strip()
        return CheckResult(
            name=f"PATH:{cli_name}",
            status=Status.OK,
            reason=version_out.split("\n")[0],
        )
    except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired) as e:
        return CheckResult(
            name=f"PATH:{cli_name}",
            status=Status.WARN,
            reason=f"could not run {cli_name} --version: {e}",
        )


def check_env_dir(
    var_name: str, env_value: str | None, *, hint: str | None = None
) -> CheckResult:
    """Check that an env var is set and points to an existing directory.

    ``hint``, when given, is appended to the WARN/FAIL reason to tell the
    user where and how to set the variable. It is omitted from the OK reason
    — once the value is valid, there's nothing left to point the user at.
    """
    name = f"ENV:{var_name}"
    if env_value is None:
        reason = "not set"
        if hint:
            reason = f"{reason} — {hint}"
        return CheckResult(name=name, status=Status.WARN, reason=reason)
    p = Path(env_value)
    if not p.is_dir():
        reason = f"set to {env_value!r} but directory does not exist"
        if hint:
            reason = f"{reason} — {hint}"
        return CheckResult(name=name, status=Status.FAIL, reason=reason)
    return CheckResult(name=name, status=Status.OK, reason=str(p))


def check_session_root_access(
    var_name: str, env_value: str | None, settings_data: dict[str, Any]
) -> CheckResult | None:
    """WARN when a configured session root is not covered by settings.json's additionalDirectories.

    Coverage is decided by ``roots.covering_entry``, the rule ``ccd`` also uses for its launch
    hint. An unset or missing root is reported by the ``ENV:`` checks, so it yields no result
    here.
    """
    if not env_value:
        return None
    root = Path(env_value).expanduser()
    if not root.is_dir():
        return None
    name = f"settings:additionalDirectories:{var_name}"
    entry = covering_entry(root, settings_data)
    if entry is not None:
        return CheckResult(name=name, status=Status.OK, reason=f"{root} is covered by {entry}")
    return CheckResult(
        name=name,
        status=Status.WARN,
        reason=(
            f"{root} is not under any permissions.additionalDirectories entry in "
            f"~/.claude/settings.json - add it (or a parent such as your home directory) so "
            f"sessions can read and edit sibling projects"
        ),
    )


def _check_bun_tool(
    name: str, *, install_hint: str, bin_dir: Path | None, timeout: float
) -> CheckResult:
    """WARN-only check for an optional bun-installed tool (see `bun_tools.resolve`)."""
    check_name = f"deps:{name}"
    resolved = bun_tools.resolve(name, bin_dir=bin_dir)
    if resolved is None:
        return CheckResult(name=check_name, status=Status.WARN, reason=f"{name!r} not found; {install_hint}")
    if not resolved.on_path:
        found_dir = Path(resolved.path).parent
        return CheckResult(
            name=check_name,
            status=Status.WARN,
            reason=(
                f"installed at {resolved.path} but {found_dir} is not on PATH; add it to PATH "
                f"(for non-interactive shells too: ~/.zshenv for zsh, ~/.profile for bash)"
            ),
        )
    try:
        result = subprocess.run(
            [resolved.path, "--version"], capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return CheckResult(
            name=check_name, status=Status.WARN, reason=f"could not run {name} --version: {e}"
        )
    if result.returncode != 0:
        return CheckResult(
            name=check_name, status=Status.WARN, reason=f"{name} --version exited {result.returncode}"
        )
    return CheckResult(
        name=check_name,
        status=Status.OK,
        reason=(result.stdout + result.stderr).strip().split("\n")[0],
    )


def check_bun(bin_dir: Path | None = None, timeout: float = 5.0) -> CheckResult:
    """WARN (never FAIL) if bun, needed to install ccusage, is missing or not on PATH."""
    return _check_bun_tool(
        "bun",
        install_hint=(
            f"install with `{bun_tools.BUN_INSTALL_COMMAND}` (macOS and Linux/WSL; "
            "Linux/WSL also needs `unzip`)"
        ),
        bin_dir=bin_dir,
        timeout=timeout,
    )


def check_ccusage(bin_dir: Path | None = None, timeout: float = 5.0) -> CheckResult:
    """WARN (never FAIL) if ccusage, used by `claude-code-usage reconcile`, is missing.

    ccusage is optional: claude-code-usage works without it apart from `reconcile`.
    """
    return _check_bun_tool(
        "ccusage",
        install_hint=f"install bun first (see deps:bun), then `{bun_tools.CCUSAGE_INSTALL_COMMAND}`",
        bin_dir=bin_dir,
        timeout=timeout,
    )


def check_settings_json(settings_path: Path) -> CheckResult:
    """Verify settings.json exists and is valid JSON."""
    name = "settings.json"
    if not settings_path.exists():
        return CheckResult(name=name, status=Status.FAIL, reason=f"not found: {settings_path}")
    try:
        with settings_path.open() as f:
            json.load(f)
        return CheckResult(name=name, status=Status.OK, reason=str(settings_path))
    except json.JSONDecodeError as e:
        return CheckResult(name=name, status=Status.FAIL, reason=f"invalid JSON: {e}")
    except OSError as e:
        return CheckResult(name=name, status=Status.FAIL, reason=f"cannot read: {e}")


# Claude Code merges ``env`` from several settings files; doctor reads only these two sources.
_GATE_SOURCES_NOTE = (
    "read from ~/.claude/settings.json env, else this shell; settings.local.json, project and "
    "managed settings are not read"
)


def _settings_env_string(settings: dict[str, Any], var: str) -> object:
    env_block = settings.get("env")
    return env_block.get(var) if isinstance(env_block, dict) else None


def check_confirm_gate_failure_mode(settings: dict[str, Any]) -> CheckResult:
    """FAIL when the gate's ``onFailure`` setting does not match what ``settings.json`` gates."""
    name = "confirm-8digit:on-failure"
    if set_gate_failure_mode(settings)[1]:
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason="the gate's onFailure setting does not match the gated list; run "
            "`ccst hooks install --apply`",
        )
    return CheckResult(name=name, status=Status.OK, reason="matches the gated list")


def check_confirm_gate_shell_actions(settings: dict[str, Any]) -> CheckResult:
    """FAIL when ``settings.json`` names a kind of shell action the gate does not know."""
    name = "confirm-8digit:shell-actions"
    value = _settings_env_string(settings, GATE_SHELL_ACTIONS_ENV_VAR)
    parsed = parse_shell_kinds(value if isinstance(value, str) else None)
    if parsed.unknown:
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"unknown kind(s) {', '.join(parsed.unknown)}, so every kind is on",
        )
    on = ", ".join(sorted(parsed.kinds)) or "none"
    pushes = _settings_env_string(settings, GATE_BRANCH_PUSHES_ENV_VAR)
    text = pushes if isinstance(pushes, str) else ""
    free = parse_branch_pushes_free(text)
    reason = f"kinds on in settings.json: {on}; branch pushes: {'free' if free else 'code'}"
    if not free and text.strip().lower() not in ("", "code"):
        return CheckResult(
            name=name,
            status=Status.WARN,
            reason=f"{reason} ({GATE_BRANCH_PUSHES_ENV_VAR}={text!r} is not free or code)",
        )
    return CheckResult(name=name, status=Status.OK, reason=reason)


def check_security_review(settings: dict[str, Any]) -> CheckResult:
    """Say what the Bash security review does with a dangerous command and one it could not check."""
    name = "bash-hard-deny:security-review"
    blocks = _settings_env_string(settings, bash_security_review.BLOCK_ENV_VAR) == "1"
    value = _settings_env_string(settings, review_policy.UNAVAILABLE_ENV_VAR)
    wanted = value.strip().lower() if isinstance(value, str) else ""
    known = wanted in review_policy.UNAVAILABLE_POLICIES
    answer = wanted if known else "ask"
    enforce = _settings_env_string(settings, "CCST_ENFORCE_8DIGIT")
    if isinstance(enforce, str) and enforce.strip().lower() == "warn":
        answer, blocks = "allow (CCST_ENFORCE_8DIGIT=warn)", False
    reason = f"dangerous: {'block' if blocks else 'say so and run'}; could not be checked: {answer}"
    if value is not None and not known and value != "":
        choices = ", ".join(review_policy.UNAVAILABLE_POLICIES)
        return CheckResult(
            name, Status.WARN, f"{reason} ({review_policy.UNAVAILABLE_ENV_VAR}={value!r} is not one of {choices})"
        )
    return CheckResult(name, Status.OK, reason)


def _listens(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    try:
        socket.create_connection((str(parts.hostname), parts.port or 80), timeout=1).close()
    except OSError:
        return False
    return True


def check_confirm_gate_remote_approval(
    settings: dict[str, Any], listens: Callable[[str], bool] = _listens
) -> CheckResult:
    """Say whether codes can be approved outside the conversation; FAIL when the settings are wrong."""
    name = "confirm-8digit:remote-approval"
    values = {var: _settings_env_string(settings, var) for var in (*remote_approval.ENV_VARS, remote_approval.TYPED_ENV_VAR)}
    if wrong := [var for var, value in values.items() if value is not None and not isinstance(value, str)]:
        return CheckResult(name, Status.FAIL, f"settings.json env {', '.join(wrong)} must be a string")
    parsed = remote_approval.parse_settings({var: str(value) for var, value in values.items() if value is not None})
    if parsed.problem:
        blocked = "" if parsed.typed_codes else "; no gated call can be approved until this is corrected"
        return CheckResult(name, Status.FAIL, f"{parsed.problem}{blocked}")
    if parsed.service is None:
        return CheckResult(name, Status.OK, "off: only a code typed in the conversation approves (see docs/approve-from-your-phone.md)")
    typed = "typed codes also approve" if parsed.typed_codes else "typed codes are off"
    try:
        approval_service.read_token(parsed.service)
    except approval_service.ServiceError as exc:
        return CheckResult(name, Status.FAIL, str(exc))
    if not listens(parsed.service.url):
        return CheckResult(name, Status.WARN, f"nothing answers at {parsed.service.url}; {typed}")
    kinds = _settings_env_string(settings, GATE_SHELL_ACTIONS_ENV_VAR)
    if "gate-config" not in parse_shell_kinds(kinds if isinstance(kinds, str) else None).kinds:
        return CheckResult(
            name, Status.WARN,
            f"on, but a session can replace the service's key: add gate-config to {GATE_SHELL_ACTIONS_ENV_VAR}; {typed}",
        )
    return CheckResult(
        name, Status.OK,
        f"on, through {parsed.service.url}, token in {parsed.service.token_file}; the phone shows the session's name, "
        f"a summary of the calls and the code; {typed}",
    )


def check_confirm_gate_tools(settings: dict[str, Any], process_value: str | None) -> CheckResult:
    """List the tools that need a code; FAIL when the ``settings.json`` value is not a string.

    The value there wins over the process environment, as in ``check_confirm_gate_exceptions``.
    """
    name = "confirm-8digit:gated-tools"
    value = _settings_env_string(settings, GATED_TOOLS_ENV_VAR)
    if value is not None and not isinstance(value, str):
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"settings.json env {GATED_TOOLS_ENV_VAR} must be a comma-separated string",
        )
    source = "environment" if value is None else "settings.json env"
    tools = sorted(set(parse_gated_tools(process_value if value is None else value)))
    if not tools:
        reason = f"none configured (no tool needs a code by name; {_GATE_SOURCES_NOTE})"
    else:
        reason = f"{len(tools)} from {source}: {', '.join(tools)} ({_GATE_SOURCES_NOTE})"
    return CheckResult(name=name, status=Status.OK, reason=reason)


def check_confirm_gate_exceptions(
    settings: dict[str, Any],
    process_value: str | None,
    gated_process_value: str | None = None,
) -> CheckResult:
    """Report the 8-digit gate's configured exceptions; FAIL when the value is invalid, WARN when
    a rule names a tool that is not gated (the rule then has no effect).

    Hooks receive ``settings.json`` ``env``, while the shell running ``ccst doctor`` usually
    does not, so the value there wins over the process environment. The same applies to the
    gated-tool list. Other settings layers (``settings.local.json``, project, managed) are not
    read, which the OK reasons say.
    """
    name = "confirm-8digit:exceptions"
    settings_value = _settings_env_string(settings, GATE_EXCEPTIONS_ENV_VAR)
    if settings_value is not None and not isinstance(settings_value, str):
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"settings.json env {GATE_EXCEPTIONS_ENV_VAR} must be a string holding a "
            "JSON array; the gate applies no exceptions",
        )
    gated_value = _settings_env_string(settings, GATED_TOOLS_ENV_VAR)
    if gated_value is not None and not isinstance(gated_value, str):
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"settings.json env {GATED_TOOLS_ENV_VAR} must be a comma-separated string",
        )
    if settings_value is not None:
        raw: str | None = settings_value
        source = "settings.json env"
    else:
        raw = process_value
        source = "environment"
    parsed = parse_exceptions(raw)
    if parsed.error is not None:
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"{source} {GATE_EXCEPTIONS_ENV_VAR} is invalid ({parsed.error}); "
            "the gate applies no exceptions",
        )
    if not parsed.rules:
        return CheckResult(
            name=name,
            status=Status.OK,
            reason=f"none configured (every gated call needs a code; {_GATE_SOURCES_NOTE})",
        )
    gated = parse_gated_tools(gated_value if gated_value is not None else gated_process_value)
    ungated = [describe_rule(rule) for rule in parsed.rules if rule.tool not in gated]
    if ungated:
        return CheckResult(
            name=name,
            status=Status.WARN,
            reason=f"rule(s) for a tool not in {GATED_TOOLS_ENV_VAR}, which have no effect: "
            f"{'; '.join(ungated)}",
        )
    summary = "; ".join(describe_rule(rule) for rule in parsed.rules)
    return CheckResult(
        name=name,
        status=Status.OK,
        reason=f"{len(parsed.rules)} rule(s) from {source}: {summary} ({_GATE_SOURCES_NOTE})",
    )


def _hook_command_present(settings: dict[str, Any], command: str) -> bool:
    """Return True if ``command`` appears in any hooks block in settings."""
    hooks_section = settings.get("hooks", {})
    for _event, blocks in hooks_section.items():
        for block in blocks:
            for hook_entry in block.get("hooks", []):
                if hook_entry.get("command") == command:
                    return True
    return False


def check_hook_registered(
    hook_name: str,
    settings: dict[str, Any],
) -> CheckResult:
    """Check that ccst hooks run <hook_name> is present in settings."""
    command = f"ccst hooks run {hook_name}"
    name = f"hook:{hook_name}"
    if _hook_command_present(settings, command):
        return CheckResult(name=name, status=Status.OK, reason="registered")
    return CheckResult(
        name=name,
        status=Status.WARN,
        reason=f"{command!r} not found in settings.json",
    )


def check_hooks_path(directory: Path) -> CheckResult:
    """WARN when git's effective core.hooksPath in *directory* names no folder, so git
    silently runs no hooks. Outside a repository an absolute value is still checked."""
    name = "git:hooks-path"
    try:
        problem = hooks_path.find_problem(directory, require_repository=False)
    except hooks_path.HooksPathError as exc:
        return CheckResult(name=name, status=Status.WARN, reason=f"could not check core.hooksPath: {exc}")
    if problem is None:
        return CheckResult(name=name, status=Status.OK, reason="core.hooksPath is unset or names a folder")
    return CheckResult(name=name, status=Status.WARN, reason=problem.message())


def check_commit_hooks(repo_root: str | None, *, muted_repos: frozenset[Path] = frozenset()) -> list[CheckResult]:
    """WARN when a commit hook does not call ``ccst gate pre-commit``, or is missing, where that check would act.

    One result for everything except *muted_repos* (resolved paths), then one for each of those that has a problem.
    A hook that several repositories use is muted when all of them are, and then counts for the first."""
    name = GIT_COMMIT_HOOKS_CHECK
    root = git_hooks.usable_root(repo_root)
    if git_hooks.switched_off():
        left = len(git_hooks.written(root)) + len(git_hooks.edited())
        reason = "off (CCST_GIT_HOOKS)"
        if left:
            reason += f", but {left} installed hook(s) stay active until `ccst gate uninstall-hooks --apply`"
        return [CheckResult(name=name, status=Status.OK, reason=reason)]
    surveyed = git_hooks.survey(root)
    muted = [hook for hook in surveyed if hook.repos and hook.repos <= muted_repos]
    results = [_commit_hooks_result([hook for hook in surveyed if hook not in muted])]
    for repo in sorted(muted_repos):
        result = _commit_hooks_result([hook for hook in muted if min(hook.repos) == repo])
        if result.status is not Status.OK:
            results.append(dataclasses.replace(result, scope=Scope("repo", str(repo))))
    return results


def _commit_hooks_result(hooks: list[git_hooks.HookFile]) -> CheckResult:
    name = GIT_COMMIT_HOOKS_CHECK
    lacking, missing = git_hooks.unguarded(hooks), git_hooks.missing(hooks)
    problems = []
    if lacking:
        editable = any(hook.state is git_hooks.State.EDITABLE for hook in hooks)
        fix = "`ccst install-everything --apply` adds the check to those in your global hooks folder. " if editable else ""
        problems.append(
            f"{len(lacking)} hook(s) do not check: {_first_three(lacking)}. {fix}"
            "`ccst gate install-hooks` prints the line for any other. If a tool deploys the hook, add the line to its source"
        )
    if missing:
        problems.append(
            f"{len(missing)} commit hook(s) are missing: {_first_three(missing)}. `ccst install-everything --apply` adds them"
        )
    if problems:
        return CheckResult(
            name=name, status=Status.WARN,
            reason=f"sessions can commit on a protected branch, because {'. Also, '.join(problems)}",
            check=name,
        )
    unread = sum(hook.state is git_hooks.State.UNKNOWN for hook in hooks)
    not_ours = {
        hook.path.parent for hook in hooks if hook.state is git_hooks.State.NOT_OURS and hook.path.name != "pre-push"
    }
    reason = "no commit hook is missing or lacks the check in the folders ccst writes to"
    if not_ours:
        reason += f"; {len(not_ours)} folder(s) that ccst does not write to have none, listed by `ccst gate install-hooks`"
    if unread:
        reason += f"; git could not read {unread} repositories"
    return CheckResult(name=name, status=Status.OK, reason=reason)


def check_global_ignore() -> list[CheckResult]:
    """FAIL when the user's global git ignore file lacks the present block. WARN when git tracks files that the block
    matches: ignoring a file does not stop git from tracking it."""
    name = "git:ignore"
    off = global_ignore.switched_off()
    try:
        change = global_ignore.plan()
    except global_ignore.Problem as problem:
        if off or isinstance(problem, global_ignore.NoGit):
            return [CheckResult(name, Status.OK, f"off ({global_ignore.SWITCH})" if off else str(problem))]
        return [CheckResult(name, Status.FAIL, (
            f"git may show the files that ccst makes, such as cc-sessions/, as new: {problem}. Then run "
            f"`ccst install-everything --apply`, or set {global_ignore.SWITCH}=0"
        ))]
    if off:
        left = change.state is not global_ignore.State.MISSING
        stays = f", but the block stays in {change.path} until `ccst git-ignore uninstall --apply`" if left else ""
        return [CheckResult(name, Status.OK, f"off ({global_ignore.SWITCH}){stays}")]
    if change.state is global_ignore.State.CURRENT and (elsewhere := global_ignore.without_effect()):
        results = [CheckResult(name, Status.WARN, (
            f"the block in {change.path} is up to date, but git reads another ignore file in {len(elsewhere)} folder(s): "
            f"{_first_three(elsewhere)}. `git -C <folder> config --show-origin core.excludesFile` names it. Copy the block into that "
            "file, or add the line cc-sessions/ to the folder's .gitignore"
        ))]
    elif change.state is global_ignore.State.CURRENT:
        results = [CheckResult(name, Status.OK, f"the block in {change.path} is up to date")]
    else:
        results = [CheckResult(name, Status.FAIL, (
            f"the block that makes git ignore the files that ccst makes, such as cc-sessions/, is {change.state.value} in "
            f"{change.path}. `ccst install-everything --apply` puts it right"
        ))]
    name = "git:ignored-but-tracked"
    tracked = global_ignore.tracked(global_ignore.patterns(), change.new)
    reasons = []
    if tracked.found:
        reasons.append(
            f"git tracks files that ccst makes for itself in {len(tracked.found)} folder(s): {_first_three(tracked.found)}. List them "
            "with `git ls-files -ci --exclude-standard`. To stop tracking one and keep it on disk: `git rm -r --cached <path>`. To "
            "keep them in git, add the pattern with a ! before it, for example !cc-sessions/, to that folder's .gitignore"
        )
    if tracked.not_checked:
        reasons.append(
            f"{len(tracked.not_checked)} folder(s) not checked: {_first_three(tracked.not_checked)}. `git -C <folder> status` says why"
        )
    if reasons:
        return [*results, CheckResult(name, Status.WARN, ". ".join(reasons))]
    return [*results, CheckResult(name, Status.OK, "git tracks no file that ccst makes for itself")]


def _first_three(paths: list[Path]) -> str:
    return ", ".join(map(str, paths[:3])) + (", ..." if len(paths) > 3 else "")


def check_no_stale_hooks(settings: dict[str, Any]) -> list[CheckResult]:
    """FAIL for every settings.json entry naming a hook CCST no longer has.

    :func:`check_hook_registered` only looks bundle -> settings, so it cannot
    see an entry for a hook that was removed or renamed: nothing else reads
    settings.json looking for names CCST does not recognise, and nothing
    rewrites the file unless ``ccst hooks install`` runs. That blind spot let
    three hooks dropped in 0.17.0 sit in a settings.json across two upgrades.

    FAIL rather than WARN because the consequence is a broken session, not a
    missing feature: Claude Code runs the entry on every event it is bound to
    and surfaces the failure each time.
    """
    stale: list[tuple[str, str]] = []  # (hook_name, event)
    for event, blocks in settings.get("hooks", {}).items():
        for block in blocks:
            for entry in block.get("hooks", []):
                name = hook_name_from_command(entry.get("command", ""))
                if name is not None and name not in HOOK_VERBS:
                    stale.append((name, event))

    if not stale:
        return [CheckResult(
            name="hooks:no-stale",
            status=Status.OK,
            reason="no settings.json entries for removed hooks",
        )]

    return [
        CheckResult(
            name=f"hooks:stale:{name}",
            status=Status.FAIL,
            reason=(
                f"settings.json registers 'ccst hooks run {name}' on {event}, but this "
                f"CCST has no such hook — it fails on every {event} event. Remove it with "
                f"`ccst hooks uninstall --hook {name} --apply`, or run "
                "`ccst hooks install --apply` to prune every stale entry at once"
            ),
        )
        for name, event in sorted(set(stale))
    ]


def check_no_stale_skill_symlinks(skills_target_dir: Path) -> list[CheckResult]:
    """WARN for every symlink under the installed skills directory whose target no longer
    exists - the case a bundled skill's rename or removal leaves behind
    (``ccst skills install`` only ever creates symlinks for skills currently in the bundled
    source; it never removes one for a name that stopped being bundled, and
    :func:`check_skill_symlink` only checks skills that ARE still bundled, so nothing else
    catches this). Mirrors :func:`check_no_stale_hooks`'s shape for the same underlying
    problem (a rename/removal leaving a stale registration behind), but WARN rather than
    FAIL: a broken skill symlink degrades a feature, it does not break every matching event
    of a running session the way a stale hook registration does.

    OK (no findings) if the directory doesn't exist yet - nothing to check, not an error."""
    if not skills_target_dir.is_dir():
        return [CheckResult(
            name="skills:no-stale",
            status=Status.OK,
            reason="skills directory does not exist yet",
        )]

    stale = [
        entry for entry in sorted(skills_target_dir.iterdir())
        if entry.is_symlink() and not entry.exists()
    ]

    if not stale:
        return [CheckResult(
            name="skills:no-stale",
            status=Status.OK,
            reason="no symlinks for removed/renamed skills",
        )]

    return [
        CheckResult(
            name=f"skills:stale:{entry.name}",
            status=Status.WARN,
            reason=(
                f"{entry} points to {os.readlink(entry)}, which no longer exists - the "
                f"bundled skill it named was likely renamed or removed. Safe to remove: "
                f"rm {entry}"
            ),
        )
        for entry in stale
    ]


def check_skill_symlink(skill_name: str, skill_src: Path, skills_dir: Path) -> CheckResult:
    """Check that skills_dir/<skill_name> is a valid CCST skill symlink.

    A symlink is OK if:
      - it resolves to ``skill_src`` exactly (the currently invoked ccst's
        bundled source), OR
      - it resolves to *any* directory named ``<skill_name>`` that contains a
        SKILL.md file — i.e. a different but otherwise valid CCST install
        (canonical clone vs worktree, multiple clones, pipx vs uv tool dir).

    The second case is reported as OK with a parenthetical NOTE so the user
    can spot the divergence but doctor does not FAIL on what is a legitimate
    multi-install setup.
    """
    name = f"skill:{skill_name}"
    dest = skills_dir / skill_name
    if not dest.exists() and not dest.is_symlink():
        return CheckResult(
            name=name,
            status=Status.WARN,
            reason=f"no symlink at {dest}",
        )
    if not dest.is_symlink():
        return CheckResult(
            name=name,
            status=Status.FAIL,
            reason=f"{dest} exists but is not a symlink",
        )
    actual = dest.resolve()
    expected = skill_src.resolve()
    if actual == expected:
        return CheckResult(name=name, status=Status.OK, reason=f"-> {actual}")
    if actual.is_dir() and actual.name == skill_name and (actual / "SKILL.md").is_file():
        return CheckResult(
            name=name,
            status=Status.OK,
            reason=f"-> {actual} (NOTE: different CCST install than this one at {expected})",
        )
    return CheckResult(
        name=name,
        status=Status.FAIL,
        reason=(
            f"symlink points to {actual}, which is not a valid {skill_name!r} "
            f"skill directory (expected {expected} or another CCST install)"
        ),
    )


def check_ccsched_job_registered(
    job_id: str, expected: "BundledJob | None" = None
) -> CheckResult:
    """WARN (not FAIL) if a CCST-bundled ccsched job (lib/scheduler/bundled_jobs.py) is missing,
    disabled, or — when `expected` is given — no longer matches its bundled definition.
    Recoverable by re-running `ccst ccsched-jobs install --apply` / `ccsched enable <id>` /
    `ccsched edit`, not a silent-data-loss risk (this repo's version policy reserves FAIL for
    breaking on-disk migrations, which this is not).

    `expected` is optional (default None, meaning "skip the drift check") so a caller checking a
    job id with no corresponding BundledJob at hand — or an older call site — keeps its existing
    missing/disabled-only behaviour unchanged."""
    from cc_session_tools.lib.scheduler import registry

    name = f"ccsched-job:{job_id}"
    try:
        specs = registry.load_registry()
    except registry.RegistryError as exc:
        return CheckResult(name=name, status=Status.WARN, reason=f"ccsched.db unreadable: {exc}")
    for spec in specs:
        if spec.job_id == job_id:
            if expected is not None:
                from cc_session_tools.lib.scheduler.bundled_jobs import (
                    diff_from_bundled_detail, render_field_diffs, replaced_script,
                    replaced_script_hint,
                )

                script = replaced_script(spec, expected)
                if script is not None:
                    return CheckResult(
                        name=name, status=Status.WARN,
                        reason=f"registered but {replaced_script_hint(job_id, script)}",
                    )
                changed_detail = diff_from_bundled_detail(spec, expected)
                if changed_detail:
                    field_word = "field differs" if len(changed_detail) == 1 else "fields differ"
                    return CheckResult(
                        name=name, status=Status.WARN,
                        reason=(
                            f"registered but {len(changed_detail)} {field_word} from "
                            f"the bundled definition:\n{render_field_diffs(changed_detail)}\n"
                            f"run 'ccsched edit {job_id}' to realign, or leave as your "
                            f"intentional customization"
                        ),
                    )
            if spec.enabled:
                return CheckResult(name=name, status=Status.OK, reason="registered and enabled")
            return CheckResult(
                name=name, status=Status.WARN,
                reason=f"registered but disabled — run 'ccsched enable {job_id}'",
            )
    return CheckResult(
        name=name, status=Status.WARN,
        reason="not registered — run 'ccst ccsched-jobs install --apply'",
    )


def check_self_improvement_loop(backlog_path: Path) -> CheckResult:
    """WARN when a bundled self-improvement job is registered and enabled but the loop is not
    set up (the backlog is missing or has no ``## Inbox`` line): the jobs then run weekly and
    do nothing. WARN, not FAIL - nothing is lost, the loop just idles until
    ``ccst self-improvement init``."""
    from cc_session_tools.lib.scheduler import registry
    from cc_session_tools.lib.scheduler.bundled_jobs import SELF_IMPROVEMENT_JOB_IDS
    from cc_session_tools.lib.self_improvement import state

    name = "self-improvement:loop"
    if state.loop_set_up(backlog_path):
        return CheckResult(name=name, status=Status.OK, reason=f"set up ({backlog_path})")
    try:
        specs = registry.load_registry()
    except registry.RegistryError as exc:
        return CheckResult(name=name, status=Status.WARN, reason=f"ccsched.db unreadable: {exc}")
    active = [s.job_id for s in specs if s.job_id in SELF_IMPROVEMENT_JOB_IDS and s.enabled]
    if not active:
        return CheckResult(name=name, status=Status.OK, reason="not set up; no job is enabled")
    return CheckResult(
        name=name, status=Status.WARN,
        reason=(
            f"{', '.join(active)} enabled but the loop is not set up ({backlog_path} is missing "
            "or has no '## Inbox' line), so the jobs do nothing - run "
            "'ccst self-improvement init' to turn the loop on; if you do not want it, run "
            "'ccst doctor --mute self-improvement:loop' (or disable both jobs and mute their "
            "ccsched-job checks)"
        ),
    )


def check_pypi_version(installed_version: str, timeout: float = 3.0) -> CheckResult:
    """Compare installed version against the latest on PyPI.

    Skips silently (OK, no network) if the request fails. The lookup is shared
    with the update notice (lib/update_check).
    """
    name = "version:pypi"
    result = update_check.fetch_latest_version(timeout)
    if result.failure == "status":
        return CheckResult(name=name, status=Status.OK, reason="PyPI query failed (skipped)")
    if result.version is None:
        # Network failure, import error, etc. - don't fail doctor for this
        return CheckResult(
            name=name,
            status=Status.OK,
            reason="PyPI check skipped (network unavailable or httpx not installed)",
        )
    if update_check.is_newer(result.version, installed_version):
        return CheckResult(
            name=name,
            status=Status.WARN,
            reason=f"installed {installed_version}, latest {result.version} available on PyPI",
        )
    return CheckResult(
        name=name,
        status=Status.OK,
        reason=f"installed {installed_version} is up to date",
    )


def check_install_everything_synced(
    installed_version: str,
    synced_version: str | None,
    failed_attempt: FailedAttempt | None = None,
) -> CheckResult:
    """OK when the recorded sync marker matches the running ccst version.

    WARN when it doesn't: the next non-exempt `ccst` command auto-applies it,
    so this is self-recoverable with no user action at all - same severity
    rationale as check_ccsched_job_registered.

    FAIL when an auto-apply has already been attempted and failed for this
    exact version. That state is not self-recoverable: it will keep failing
    identically on every retry (a real ~/.claude/skills/<name> directory
    blocking a symlink, unbalanced CLAUDE.md sentinels) until a human looks at
    it. doctor is exempt from auto-applying, so it can always report this
    rather than silently erasing it.
    """
    name = "install:synced"
    if synced_version == installed_version:
        return CheckResult(
            name=name, status=Status.OK,
            reason=f"install-everything last synced at {installed_version}",
        )
    if failed_attempt is not None and failed_attempt.version == installed_version:
        return CheckResult(
            name=name, status=Status.FAIL,
            reason=(
                f"installed {installed_version}, and the automatic install sync already "
                f"failed for this version (rc {failed_attempt.rc} at "
                f"{format_utc(failed_attempt.at)}) — "
                "run `ccst install-everything --apply` to see why"
            ),
        )
    if synced_version is None:
        return CheckResult(
            name=name, status=Status.WARN,
            reason=(
                f"installed {installed_version}, install-everything has never been run — "
                "it will be applied automatically on the next `ccst` command; run "
                "`ccst install-everything --apply` to do it now"
            ),
        )
    return CheckResult(
        name=name, status=Status.WARN,
        reason=(
            f"installed {installed_version}, install-everything last synced at "
            f"{synced_version} — it will be applied automatically on the next `ccst` "
            "command; run `ccst install-everything --apply` to do it now"
        ),
    )


def check_claude_md_drift(claude_md_path: Path, sessions_db_path: Path | None) -> CheckResult:
    """OK when every managed CLAUDE.md block matches the template or the text ccst last wrote.

    WARN when a block was hand-edited (it matches neither): the next install saves it as a
    backup and overwrites it with the template, so this is the last chance to move the edit
    into the template instead. WARN, not FAIL: nothing is broken, and the text is kept.
    """
    name = "install:claude-md-drift"
    try:
        edited = find_hand_edited_sections(claude_md_path, db_path=sessions_db_path)
    except (MalformedBlockError, OSError, UnicodeDecodeError) as exc:
        return CheckResult(name=name, status=Status.WARN, reason=f"cannot check {claude_md_path}: {exc}")
    if not edited:
        return CheckResult(name=name, status=Status.OK, reason="no hand-edited managed blocks")
    return CheckResult(
        name=name, status=Status.WARN,
        reason=(
            f"hand-edited managed block(s) in {claude_md_path}: {', '.join(edited)} - the next "
            "`ccst claude-md install` saves each as a backup (`ccst claude-md backups list`) "
            "and overwrites it with the template"
        ),
    )


def check_optional_claude_md_sections(claude_md_path: Path) -> list[CheckResult]:
    """WARN for each optional section that is not installed, so that the user can choose. Muting the check
    is how they say no."""
    try:
        missing = missing_optional_sections(claude_md_path)
    except (OSError, UnicodeDecodeError):
        return []  # check_claude_md_drift says that it cannot read the file
    return [
        CheckResult(
            name=claude_md_offer.check_name(section), status=Status.WARN,
            reason=(
                f"optional CLAUDE.md section, not installed: {description}. Ask the user whether they want it. To add it: "
                f"`{claude_md_offer.install_command(section)}`. To decline it: `{claude_md_offer.decline_command(section)}`"
            ),
        )
        if section in missing else
        CheckResult(name=claude_md_offer.check_name(section), status=Status.OK, reason="its markers are in the file")
        for section, description in OPTIONAL_SECTIONS.items()
    ]


# ---------- data-store health check ----------


def _nearest_existing_ancestor(path: Path) -> Path:
    """Walk up from ``path`` to the first directory that actually exists."""
    current = path
    while not current.exists():
        parent = current.parent
        if parent == current:  # reached filesystem root without finding one
            return current
        current = parent
    return current


def check_data_stores(store_paths: dict[str, Path]) -> list[CheckResult]:
    """Attempt to open each per-subsystem data store under ``data_home()``.

    ``store_paths`` maps a short store name (e.g. ``"ccmsg"``) to its resolved
    file path (e.g. ``data_home() / "ccmsg.db"``, already accounting for that
    subsystem's own env-var override) — this function never resolves paths
    itself, matching every other check in this module ("all filesystem paths
    are passed in").

    For a path ending in ``.db``: if it exists, opens it read-only via
    :func:`cc_session_tools.lib.db.connect` — a FAIL means the file is
    present but not a valid/openable SQLite database (corruption,
    permissions, wrong schema version). If it does not exist yet, this is
    expected before first use — every store creates its own schema on first
    real ``connect(path, ddl=...)`` call (data-store-uplift overview, binding
    decision 8) — so this WARNs rather than FAILs, unless the nearest
    existing ancestor directory is not writable, in which case first use
    would also fail, so this FAILs instead.

    For a path not ending in ``.db`` (``claude-flags.json`` is a flat JSON
    file, not a SQLite store — see Phase 6): the same
    exists/invalid-is-FAIL, missing/WARN-unless-unwritable-ancestor
    treatment applies, but "invalid" is checked via ``json.load`` instead of
    ``db.connect``.
    """
    results: list[CheckResult] = []
    for store_name, path in store_paths.items():
        name = f"data-store:{store_name}"
        if path.exists():
            try:
                if path.suffix == ".db":
                    conn = _db_connect(path, readonly=True)
                    conn.execute("PRAGMA schema_version").fetchone()
                    conn.close()
                else:
                    with path.open() as f:
                        json.load(f)
                results.append(CheckResult(name=name, status=Status.OK, reason=str(path)))
            except (sqlite3.DatabaseError, sqlite3.OperationalError, json.JSONDecodeError, OSError) as e:
                results.append(
                    CheckResult(
                        name=name,
                        status=Status.FAIL,
                        reason=f"{path} exists but failed to open: {e}",
                    )
                )
            continue

        ancestor = _nearest_existing_ancestor(path)
        if os.access(ancestor, os.W_OK):
            results.append(
                CheckResult(
                    name=name,
                    status=Status.WARN,
                    reason=f"not yet created; will be created at {path} on first use",
                )
            )
        else:
            results.append(
                CheckResult(
                    name=name,
                    status=Status.FAIL,
                    reason=f"not yet created and {ancestor} is not writable",
                )
            )
    return results


# ---------- pending data-store migration check ----------


@dataclass(frozen=True)
class LegacyMigrationPaths:
    """Old on-disk locations for the four stores that gained a one-shot
    migration script in the 1.0.0 data-store restructure, plus the new
    ``data_home`` root their SQLite replacements live under."""

    ccmsg_old_root: Path
    ccsched_old_dir: Path
    tags_dir: Path
    mutes_file: Path
    telemetry_old_dir: Path
    data_home: Path


def _count_legacy_ccmsg(old_root: Path) -> int:
    if not old_root.is_dir():
        return 0
    return sum(1 for p in old_root.rglob("*.md") if p.is_file() and ".locks" not in p.parts)


def _count_legacy_ccsched(old_dir: Path) -> int:
    if not old_dir.is_dir():
        return 0
    return sum(1 for p in old_dir.rglob("*") if p.is_file())


def _count_legacy_sessions(tags_dir: Path, mutes_file: Path) -> int:
    count = len(list(tags_dir.glob("*.tag"))) if tags_dir.is_dir() else 0
    if mutes_file.is_file():
        try:
            data = json.loads(mutes_file.read_text())
        except (OSError, json.JSONDecodeError):
            data = None
        if isinstance(data, dict):
            count += len(data)
    return count


def _count_legacy_telemetry(log_dir: Path) -> int:
    if not log_dir.is_dir():
        return 0
    return sum(
        1 for n in ("fires.jsonl", "fires.jsonl.1", "fires.jsonl.2", "fires.jsonl.3")
        if (log_dir / n).is_file()
    )


def _migration_recorded(db_path: Path, marker_name: str) -> bool:
    """True if ``db_path`` records ``marker_name`` as an applied migration.

    Single implementation shared by all four common stores. Row counts are not a usable
    signal here: each store's writer starts inserting the moment CCST is installed, well
    before any migration runs, so a non-empty table means "somebody wrote something", not
    "the legacy data was imported" - only an explicit marker can tell the two apart.

    Never creates the store: a fresh install (nothing to check) must leave the filesystem
    exactly as it found it.
    """
    if not db_path.exists():
        return False
    try:
        conn = _db_connect(db_path, readonly=True)
    except (sqlite3.DatabaseError, sqlite3.OperationalError, OSError):
        return False
    try:
        return _migration_applied(conn, marker_name)
    except sqlite3.DatabaseError:
        # sqlite3.OperationalError ("no such table: migrations") is the common case for a
        # pre-marker schema; a corrupt file also reaches here, not the connect() guard
        # above, because sqlite3.connect() opens lazily and only fails once a statement
        # actually touches the file - both count as "can't tell, so not recorded".
        return False
    finally:
        conn.close()


def _sessions_marker() -> str:
    from cc_session_tools.lib.sessions_db import LEGACY_FLAT_FILE_MIGRATION

    return LEGACY_FLAT_FILE_MIGRATION


def _sessions_db_is_pre_uuid(db_path: Path) -> bool:
    """`sessions_db.pre_uuid_sessions_table`, with an unreadable file counting as not pre-uuid
    (other checks already report a database that fails to open)."""
    from cc_session_tools.lib import sessions_db

    try:
        return sessions_db.pre_uuid_sessions_table(db_path)
    except sqlite3.DatabaseError:
        return False


def check_pending_data_store_migration(
    paths: LegacyMigrationPaths, *, sessions_db_path: Path | None = None,
) -> list[CheckResult]:
    """Detect legacy flat-file data left over from a pre-1.0.0 install.

    :func:`check_data_stores` can't distinguish a fresh install (nothing to
    migrate) from an upgrade that hasn't run the one-shot migration yet
    (legacy data present, new store empty) — both read as "not yet created,
    expected before first use". This check makes that distinction explicit:

    - No legacy data found -> OK (fresh install or already cleaned up).
    - Legacy data found, migration not yet run -> FAIL: the upgrade is
      silently sitting on unmigrated data until ``ccst migrate all`` is run.
    - Legacy data found, migration already run -> WARN: the old files weren't
      deleted (or deletion failed partway); no data is at risk, just
      uncommitted cleanup.

    "Has the migration run?" is answered by an explicit marker for all four stores
    (`_migration_recorded`), never inferred from row counts - a heuristic that was wrong
    wherever the new code writes to the store before any migration happens: each store
    fills from the first hook fire after install, so counting rows reported "already
    migrated" for anyone who opened a session before migrating, and the FAIL that should
    have prompted them never fired.

    `sessions_db_path` is the sessions.db the `sessions` finding reads; pass the same path the
    3.0.0 uuid check uses so the two findings can never describe different files (defaults to
    `paths.data_home / "sessions.db"`).
    """
    from cc_session_tools.lib.messaging.repository import (
        LEGACY_FLAT_FILE_MIGRATION as _CCMSG_MIGRATION,
    )
    from cc_session_tools.lib.scheduler.store import (
        LEGACY_FLAT_FILE_MIGRATION as _CCSCHED_MIGRATION,
    )
    from cc_session_tools.lib.sessions_db import (
        LEGACY_FLAT_FILE_MIGRATION as _SESSIONS_MIGRATION,
    )
    from cc_session_tools.lib.telemetry_store import LEGACY_JSONL_MIGRATION as _TELEMETRY_MIGRATION

    sources: dict[str, tuple[tuple[Path, ...], int, Path, str]] = {
        "ccmsg": (
            (paths.ccmsg_old_root,),
            _count_legacy_ccmsg(paths.ccmsg_old_root),
            paths.data_home / "ccmsg.db",
            _CCMSG_MIGRATION,
        ),
        "ccsched": (
            (paths.ccsched_old_dir,),
            _count_legacy_ccsched(paths.ccsched_old_dir),
            paths.data_home / "ccsched.db",
            _CCSCHED_MIGRATION,
        ),
        "sessions": (
            (paths.tags_dir, paths.mutes_file),
            _count_legacy_sessions(paths.tags_dir, paths.mutes_file),
            sessions_db_path if sessions_db_path is not None else paths.data_home / "sessions.db",
            _SESSIONS_MIGRATION,
        ),
        "telemetry": (
            (paths.telemetry_old_dir,),
            _count_legacy_telemetry(paths.telemetry_old_dir),
            paths.data_home / "telemetry.db",
            _TELEMETRY_MIGRATION,
        ),
    }

    results: list[CheckResult] = []
    for store_name, (old_paths, legacy_count, new_db_path, marker_name) in sources.items():
        name = f"migration-to-1.0.0:{store_name}"
        if legacy_count == 0:
            results.append(
                CheckResult(name=name, status=Status.OK, reason="no legacy data found — nothing to migrate")
            )
            continue

        existing = ", ".join(str(p) for p in old_paths if p.exists())
        already_migrated = _migration_recorded(new_db_path, marker_name)
        evidence = f"the import is recorded in {new_db_path.name}"
        if not already_migrated:
            rebuild_note = ""
            if store_name == "sessions" and _sessions_db_is_pre_uuid(new_db_path):
                rebuild_note = (
                    f" It will first rebuild {new_db_path.name} to the 3.0.0 uuid schema "
                    "(taking a backup; close any running `claude` sessions first) - the "
                    "import cannot write to the old schema."
                )
            results.append(
                CheckResult(
                    name=name,
                    status=Status.FAIL,
                    reason=(
                        f"{legacy_count} unmigrated item(s) at {existing}; run "
                        "`ccst migrate all` from a plain terminal (NOT inside a Claude Code "
                        "session — the delete step is blocked by bash-hard-deny) to migrate "
                        f"into {new_db_path}.{rebuild_note}"
                    ),
                )
            )
        else:
            results.append(
                CheckResult(
                    name=name,
                    status=Status.WARN,
                    reason=(
                        f"migration already ran ({evidence}) but old files remain at "
                        f"{existing} — safe to remove once verified"
                    ),
                )
            )
    return results


def check_pending_pdata_migration(projects_roots: list[Path]) -> list[CheckResult]:
    """Warn about ccst pdata init runs whose archived-but-undeleted migrated-source
    originals (spec §7.1 step 7) are still sitting under a project's
    .pdata-migrated/ directory. Mirrors check_pending_data_store_migration()'s
    pattern but is WARN-only: unlike the CCST-infra migration that check covers,
    there is no version upgrade forcing every project through ccst pdata init, so
    a project with no .pdata-migrated/ directory at all is a completely normal,
    unremarkable state — nothing to FAIL on. Reuses init_paths.py's own
    MIGRATED_ARCHIVE_DIRNAME/MIGRATED_MANIFEST_FILENAME constants (the same ones
    cutover.py writes to) rather than re-typing the literal strings, so the two
    can never drift apart."""
    pending: list[tuple[Path, Path, int]] = []
    for project_dir in _project_folders(projects_roots):
        archive_dir = project_dir / MIGRATED_ARCHIVE_DIRNAME
        if not os.path.isdir(archive_dir):
            continue
        remaining = [
            p for p in archive_dir.rglob("*")
            if p.is_file() and p.name != MIGRATED_MANIFEST_FILENAME
        ]
        if remaining:
            pending.append((project_dir, archive_dir, len(remaining)))

    if not pending:
        return [CheckResult(
            name=PDATA_INIT_PENDING_CHECK, status=Status.OK,
            reason="no archived-but-undeleted migration sources found",
        )]

    return [
        _folder_result(
            PDATA_INIT_PENDING_CHECK, project_dir, Status.WARN,
            (
                f"{count} archived migrated-source file(s) remain at {archive_dir} — "
                "safe to remove once verified (ccst pdata init never deletes "
                "automatically, spec §7.1 step 7; manual delete only)"
            ),
        )
        for project_dir, archive_dir, count in pending
    ]


def check_pdata_projects_root(roots: list[Path]) -> list[CheckResult]:
    """A project's pdata files in two projects folders: only the first folder's are used. FAIL
    while the used one has no published dump, since the data may then be only in the other. WARN for a folder that cannot be read:
    no check of a project's files looked there."""
    name = PDATA_PROJECTS_ROOT_CHECK
    markers = (DUMP_ROOT_DIR_NAME, MIGRATED_ARCHIVE_DIRNAME, PROPOSAL_FILENAME, LEGACY_PROPOSAL_FILENAME)
    results = [
        CheckResult(name=name, status=Status.WARN, reason=f"{root} cannot be read, so the projects in it were not checked")
        for root in roots if os.path.isdir(root) and not can_list(root)
    ]
    for ignored_root in roots[1:]:
        for ignored in _project_folders([ignored_root]):
            used = roots[0] / ignored.name
            if not os.path.isdir(used) or used.resolve() == ignored.resolve():
                continue
            if not any(os.path.exists(ignored / marker) for marker in markers):
                continue
            published = any((used / DUMP_ROOT_DIR_NAME).rglob("latest.sql"))
            results.append(_folder_result(
                name, ignored, Status.WARN if published else Status.FAIL,
                (
                    f"{used} is this project's folder, but {ignored} also holds pdata files, which are not "
                    "read or updated. Compare the two and merge anything missing into the first by hand; "
                    f"to use {ignored_root} for every project, set CCST_PROJECTS_ROOT={ignored_root}"
                ),
            ))
    return results or [CheckResult(name=name, status=Status.OK, reason=f"projects live in {roots[0]}")]


def check_pdata_store_names(roots: list[Path]) -> list[CheckResult]:
    """FAIL for each store and project folder whose name holds ``:``. No command opens one: releases before 6.24.0 made them
    from a qualified name (``project:<name>``), and records written there are missing from the real store."""
    from cc_session_tools.lib.pdata import store

    db_dir = store.project_db_dir()
    store_folders = [db_dir, *(db_dir / f"{kind}s" for kind in KINDS)]
    found = [path for folder in store_folders if os.path.isdir(folder) for path in sorted(folder.glob("*:*.db"))]
    found += [folder for folder in _project_folders(roots) if ":" in folder.name]
    return [
        CheckResult(
            name=PDATA_STORE_NAMES_CHECK, status=Status.FAIL,
            reason=f"{path} cannot be used: a name cannot hold ':'. Move what it holds to the real project, or rename it",
        )
        for path in found
    ] or [CheckResult(name=PDATA_STORE_NAMES_CHECK, status=Status.OK, reason="every store and project folder has a usable name")]


def check_names_migration() -> list[CheckResult]:
    """FAIL for every store and message that is not in the form of 7.0.0: commands refuse those records or cannot find them."""
    from cc_session_tools.lib import names_migration

    try:
        found = names_migration.problems()
    except OSError as exc:
        return [CheckResult(NAMES_MIGRATION_CHECK, Status.FAIL, f"the record stores cannot be listed: {exc}")]
    return [
        _project_result(NAMES_MIGRATION_CHECK, ref, Status.FAIL, text) if ref else CheckResult(NAMES_MIGRATION_CHECK, Status.FAIL, text)
        for ref, text in found
    ] or [CheckResult(NAMES_MIGRATION_CHECK, Status.OK, "every record store and message is in the form of 7.0.0")]


def check_names() -> list[CheckResult]:
    """WARN for what ``ccst names check`` finds in folders and instruction files. Opens no store."""
    from cc_session_tools.lib import names_check

    fine = {
        NAMES_NO_FOLDER_CHECK: "every record store has its project folder",
        NAMES_CASE_CHECK: "no two names differ only in case",
        NAMES_TEXTS_CHECK: "no instruction file that `ccst names rewrite` reads gives a bare name in a command",
    }
    results = [
        CheckResult(name, Status.WARN, f"could not be checked: {finding.text}") for finding in names_check.root_findings() for name in fine
    ]
    for finding in (*names_check.folder_findings(), *names_check.text_findings()):
        if finding.about is names_check.About.NO_FOLDER and finding.project is not None:
            results.append(_project_result(NAMES_NO_FOLDER_CHECK, Ref("project", finding.project), Status.WARN, finding.text))
        elif finding.about is not None:
            results.append(CheckResult(finding.about.value, Status.WARN, finding.text))
    warned = {result.check or result.name for result in results}
    return [*results, *(CheckResult(name, Status.OK, reason) for name, reason in fine.items() if name not in warned)]


def _fmt_epoch(epoch: int) -> str:
    return format_utc_epoch(epoch)


def check_pdata_verify(projects: list[Ref]) -> list[CheckResult]:
    """Read (never run) each project's most recently persisted `ccst pdata verify` result — a
    background ccsched job produces it, this only reports it (spec §8.2's own "feeding failures
    into ccst doctor... rather than only running silently in the background"). A project with no
    verify db yet, or that has never had a verify run, WARNs rather than FAILing — matching
    check_pending_data_store_migration's own precedent that an unremarkable not-yet-run state
    should never read as broken.

    Deliberately takes validated project *names*, not pre-resolved Path objects like
    check_data_stores()'s `store_paths` — unlike a generic file-backed store, a project's pdata
    store is never addressed by raw path anywhere in this codebase (service.py, repository.py,
    verify.py itself are all keyed by project name; repository.connect(project) does the one
    env-var-aware path lookup, in one place). Accepting a Path here would mean either duplicating
    that lookup a second time in ccst.py just to hand doctor.py something it then discards in
    favour of calling verify.last_run(project) anyway, or threading a parallel path-based entry
    point through verify.py that nothing else needs. The project name *is* this check's resolved
    handle, in the same sense that store_paths' Path values are check_data_stores()'s."""
    from cc_session_tools.lib.pdata import verify

    results: list[CheckResult] = []
    for project in projects:
        summary = verify.last_run(project)
        if summary is None:
            results.append(_project_result(
                PDATA_VERIFY_CHECK, project, Status.WARN, "ccst pdata verify has not run yet for this project",
            ))
            continue
        if summary.status == "OK":
            results.append(_project_result(
                PDATA_VERIFY_CHECK, project, Status.OK, f"last run {_fmt_epoch(summary.run_at)}, no issues",
            ))
        else:
            status = Status.FAIL if summary.status == "FAIL" else Status.WARN
            results.append(_project_result(
                PDATA_VERIFY_CHECK, project, status, (
                    f"last run {_fmt_epoch(summary.run_at)}: {len(summary.issues)} "
                    f"issue(s), worst={summary.status} — run 'ccst pdata verify "
                    f"--project {project.quoted}' for details"
                ),
            ))
    return results


def pdata_uuid_migration_remedy(project: Ref) -> str:
    """What to run for `project`'s pending format 4 migration: the command, where to run it,
    and where the runbook lives. Shared by this check and the `pending-migration` hook."""
    from cc_session_tools.lib.pdata import formats

    return (
        f"run `{formats.MIGRATE_COMMAND} --project {project.quoted}` (dry run), then "
        f"`{formats.MIGRATE_COMMAND} --write --project {project.quoted}`, from a plain terminal with "
        f"no `claude` session running; follow {formats.RUNBOOK_PATH} in the claude-code-session-tools "
        f"repository (every machine sharing the project must be converged first)"
    )


def check_pm_records(projects: list[Ref]) -> list[CheckResult]:
    """WARN for each project that has adopted the record standard and holds records breaking it
    (imports, merges from another machine and records older than adoption are not checked on
    write). Read-only."""
    from cc_session_tools.lib.pm import standard

    results: list[CheckResult] = []
    for project in projects:
        try:
            if not standard.is_adopted(project):
                continue
            broken = standard.violations(project)
        except (OSError, sqlite3.Error, ValueError) as exc:
            results.append(_project_result(
                PM_RECORDS_CHECK, project, Status.WARN, f"could not check: {exc}"))
            continue
        if broken:
            results.append(_project_result(
                PM_RECORDS_CHECK, project, Status.WARN,
                f"{len(broken)} record(s) break the standard: run `ccst pm status --project {project.quoted}`",
            ))
    return results or [CheckResult(name=PM_RECORDS_CHECK, status=Status.OK, reason="no record problems")]


def check_pdata_uuid_migration(projects: list[Ref]) -> list[CheckResult]:
    """FAIL for each project whose pdata database still has format 3 (integer) record ids, or
    whose schema format and `pdata-uuid-ids` marker disagree. Every `ccst pdata` record verb,
    the sync hook and the scheduled jobs refuse a format 3 database, so this is the doctor's
    view of the same state (design D6a). Opens each database read-only and never creates one.

    One result per project, named `<PDATA_UUID_MIGRATION_CHECK>:<project>` so a project can be
    muted on its own; a single OK result when there are no project databases."""
    from cc_session_tools.lib.pdata import formats, store

    if not projects:
        return [CheckResult(
            name=PDATA_UUID_MIGRATION_CHECK, status=Status.OK,
            reason="no pdata project databases - nothing to migrate",
        )]

    results: list[CheckResult] = []
    for project in projects:
        db_path = store.db_path(project)
        try:
            fmt = formats.database_format(db_path)
        except formats.UnknownPdataFormatError as exc:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.FAIL, f"{db_path}: {exc}"))
            continue
        except sqlite3.DatabaseError as exc:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.FAIL, f"{db_path} exists but failed to open: {exc}",
            ))
            continue
        if fmt is None:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.OK, "no database - nothing to migrate",
            ))
            continue
        marker = _migration_recorded(db_path, formats.UUID_IDS_MIGRATION)
        remedy = pdata_uuid_migration_remedy(project)
        if fmt == formats.PDATA_FORMAT_INTEGER_IDS and not marker:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.FAIL, (
                    "database is format 3 (integer record ids); record commands, sync and "
                    f"the pdata jobs refuse it until it is migrated - {remedy}"
                ),
            ))
        elif fmt == formats.PDATA_FORMAT_INTEGER_IDS:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.FAIL, (
                    f"the {formats.UUID_IDS_MIGRATION} marker is recorded but the database is "
                    "still format 3 (integer record ids) - it was restored from a pre-migration "
                    f"backup or the marker was copied in; back up {db_path}, then {remedy}"
                ),
            ))
        elif not marker:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.FAIL, (
                    "database is format 4 but the "
                    f"{formats.UUID_IDS_MIGRATION} marker is missing - an earlier "
                    f"`{formats.MIGRATE_COMMAND} --write` stopped before finishing; re-run "
                    f"`{formats.MIGRATE_COMMAND} --write --project {project.quoted}` from a plain "
                    "terminal to finish it"
                ),
            ))
        else:
            results.append(_project_result(
                PDATA_UUID_MIGRATION_CHECK, project, Status.OK, "database is format 4 (UUID record ids)",
            ))
    return results


def check_sessions_project_dir_absolute(sessions_db_path: Path) -> list[CheckResult]:
    """WARN if any sessions.db row has a non-absolute project_dir. Every reader that
    scopes --global by root (ccs.py, sessions.find_matching_sessions) compares
    project_dir.parent against a resolved, absolute root — a relative project_dir can
    never match, so the row becomes permanently invisible to --global listings without
    ever raising an error. Not FAIL: it degrades --global listings but does not block
    core functionality, and `ccst repair sessions` fixes it non-destructively.

    FAILs instead if sessions.db exists but isn't a valid SQLite file — same
    "exists but failed to open" treatment check_data_stores already gives
    this exact condition for other stores; sqlite3.connect() opens lazily
    and only fails once find_non_absolute_rows actually queries the file, so
    this must be caught here rather than assumed impossible.

    Deliberately skipped (WARN, not this function's usual FAIL-on-open-error path) when
    sessions.db has not yet run the 3.0.0 uuid migration: find_non_absolute_rows() reads
    via sessions_db.list_sessions(), which selects the `uuid` column the pre-migration
    schema doesn't have - reachable and confirmed against a real pre-migration file, not
    hypothetical. Reporting that as "exists but failed to open" would be actively
    misleading (the file opens fine) and duplicate the clearer, already-actionable
    migration-to-3.0.0:sessions-uuid FAIL with a confusing second one."""
    import sqlite3

    from cc_session_tools.lib import db as db_lib
    from cc_session_tools.lib import sessions_db, sessions_repair

    if sessions_db_path.exists():
        try:
            conn = db_lib.connect(sessions_db_path, readonly=True)
            try:
                schema_migrated = sessions_db.sessions_schema_is_uuid_keyed(conn)
            finally:
                conn.close()
        except sqlite3.DatabaseError:
            schema_migrated = None  # let the FAIL-on-open-error path below report this
        else:
            if not schema_migrated:
                return [CheckResult(
                    name="sessions:project-dir-absolute", status=Status.WARN,
                    reason=(
                        "sessions.db has not yet run the 3.0.0 uuid migration - this check "
                        "will run normally once `ccst sessions migrate-uuid --write` "
                        "completes (see migration-to-3.0.0:sessions-uuid above)"
                    ),
                )]

    try:
        bad = sessions_repair.find_non_absolute_rows(path=sessions_db_path)
    except sqlite3.DatabaseError as exc:
        return [CheckResult(
            name="sessions:project-dir-absolute", status=Status.FAIL,
            reason=f"{sessions_db_path} exists but failed to open: {exc}",
        )]
    if not bad:
        return [CheckResult(
            name="sessions:project-dir-absolute", status=Status.OK,
            reason="all sessions.db rows have an absolute project_dir",
        )]
    return [CheckResult(
        name="sessions:project-dir-absolute", status=Status.WARN,
        reason=(
            f"{len(bad)} sessions.db row(s) have a non-absolute project_dir and are "
            "invisible to `ccl`/`ccs --global` — run 'ccst repair sessions --dry-run' "
            "to see them, then --execute to fix"
        ),
    )]


def check_sessions_uuid_migration(
    sessions_db_path: Path, *, legacy_sessions_pending: bool = False,
) -> list[CheckResult]:
    """FAIL if sessions.db still has the pre-3.0.0 (project_dir, basename) primary key -
    forked sessions (Ctrl-L) silently clobber each other's activity rows until
    `ccst sessions migrate-uuid --write` runs. Distinguishes "never migrated" from
    "migrated, marker lost" from "genuinely migrated" via the two-signal design (PK
    ordinals + an explicit marker) rather than inferring from row counts - see design.md
    Decision 1-2 in openspec/changes/release-3-0-0/. Modeled on
    verify._check_manifest_missing_with_evidence(), not the 1.0.0
    check_pending_data_store_migration() pattern: this migration has no legacy flat-file
    source to key detection on, so that pattern doesn't transfer.

    A sessions.db that doesn't exist yet reads OK: connect() records the migration
    marker at creation time for any brand-new file (sessions_db.py), so a genuinely
    fresh install is never in a pending state - there is simply nothing to check here
    yet, and this check must not create the file itself just to inspect it.

    `legacy_sessions_pending` says the 1.0.0 flat-file import is also still pending; the two FAIL
    branches then note that `ccst migrate all` performs both, in the order that works."""
    import sqlite3

    from cc_session_tools.lib import db as db_lib
    from cc_session_tools.lib import sessions_db

    name = "migration-to-3.0.0:sessions-uuid"
    if not sessions_db_path.exists():
        return [CheckResult(
            name=name, status=Status.OK,
            reason="no sessions.db yet — nothing to migrate",
        )]

    try:
        conn = db_lib.connect(sessions_db_path, readonly=True)
    except sqlite3.DatabaseError as exc:
        return [CheckResult(
            name=name, status=Status.FAIL,
            reason=f"{sessions_db_path} exists but failed to open: {exc}",
        )]
    try:
        try:
            pk_is_uuid_keyed = sessions_db.sessions_schema_is_uuid_keyed(conn)
        except sqlite3.DatabaseError as exc:
            # sqlite3.connect() opens lazily - a corrupt file only fails once a
            # statement actually touches it, which is here, not the connect() above.
            return [CheckResult(
                name=name, status=Status.FAIL,
                reason=f"{sessions_db_path} exists but failed to open: {exc}",
            )]
        try:
            marker_present = db_lib.migration_applied(conn, sessions_db.SESSIONS_UUID_MIGRATION)
        except sqlite3.DatabaseError:
            # "no such table: migrations" is the expected shape of a pre-marker schema
            # (matches _migration_recorded()'s identical handling for the 1.0.0 checks) -
            # not evidence of corruption, just "can't confirm recorded, so not recorded".
            marker_present = False
    finally:
        conn.close()

    remediation = (
        "run `ccst sessions migrate-uuid --write` from a plain terminal with no other "
        "`claude` session running (it takes a backup first; see --help)"
    )
    if legacy_sessions_pending:
        remediation += (
            "; the legacy import is also pending, and `ccst migrate all` performs both in "
            "the order that works"
        )
    if not pk_is_uuid_keyed and not marker_present:
        return [CheckResult(
            name=name, status=Status.FAIL,
            reason=f"sessions.db has not been migrated to the fork-aware schema — {remediation}",
        )]
    if not pk_is_uuid_keyed and marker_present:
        return [CheckResult(
            name=name, status=Status.FAIL,
            reason=(
                "sessions.db's migration marker is present but the schema is still the old "
                f"2-column primary key — the schema was reverted or the marker was copied "
                f"from another file; back up the current file, then {remediation}"
            ),
        )]
    if pk_is_uuid_keyed and not marker_present:
        return [CheckResult(
            name=name, status=Status.WARN,
            reason=(
                "sessions.db's schema is already fork-aware but its completion marker is "
                "missing — functionally fine, but unexpected; if this wasn't caused by manual "
                "editing of sessions.db, no action is needed"
            ),
        )]
    return [CheckResult(
        name=name, status=Status.OK,
        reason="sessions.db is migrated to the fork-aware schema",
    )]


# ---------- high-level runner ----------


def run_all_checks(
    *,
    installed_version: str,
    settings_path: Path,
    bundle_path: Path,
    skills_source_dir: Path | None,
    skills_target_dir: Path,
    env: dict[str, str | None],
    skip_pypi: bool = False,
    store_paths: dict[str, Path] | None = None,
    legacy_migration_paths: LegacyMigrationPaths | None = None,
    projects_roots: list[Path] | None = None,
    pdata_verify_projects: list[Ref] | None = None,
    sessions_db_path: Path | None = None,
    synced_version: str | None = None,
    failed_attempt: FailedAttempt | None = None,
    claude_md_path: Path | None = None,
    self_improvement_backlog: Path | None = None,
    git_directory: Path | None = None,
    muted_repos: frozenset[Path] = frozenset(),
    names: bool = False,
) -> list[CheckResult]:
    """Run the full doctor suite and return results.

    Parameters
    ----------
    installed_version:
        The ``__version__`` string of the installed package.
    settings_path:
        Path to ``~/.claude/settings.json``.
    bundle_path:
        Path to the bundled ``config/hooks-bundle.json``.
    skills_source_dir:
        Bundled skills directory (may be None if discovery fails).
    skills_target_dir:
        Target skills directory (usually ``~/.claude/skills/``).
    env:
        Dict with relevant env var names → values (or None).
    skip_pypi:
        If True, skip the PyPI version check.
    store_paths:
        Dict mapping short store name -> resolved file path; when None,
        data-store checks are skipped (used by callers/tests that don't care
        about them).
    legacy_migration_paths:
        Old on-disk locations for the pre-1.0.0 flat-file stores; when None,
        the pending-migration check is skipped.
    projects_roots:
        Every folder that can hold project folders, the preferred one first
        (``store.project_folders_roots()``); when None, the checks on project
        folders are skipped.
    pdata_verify_projects:
        Project names whose last persisted ``ccst pdata verify`` result should
        be reported; when None, the pdata-verify checks are skipped. Never
        triggers a verify run — only reads what the recurring job left behind.
    sessions_db_path:
        Path to sessions.db; when None, the project_dir-absolute check is
        skipped.
    synced_version:
        The version ``install-everything --apply`` last succeeded for, or
        None if it has never been recorded.
    failed_attempt:
        The most recently recorded auto-apply failure, or None if the last
        attempt succeeded (or none has been recorded).
    claude_md_path:
        The global CLAUDE.md to check for hand-edited managed blocks; when None, that check
        is skipped.
    self_improvement_backlog:
        The self-improvement backlog; when None, the loop set-up check is skipped.
    git_directory:
        Where to check git's core.hooksPath; when None, that check and the ones on commit hooks
        and on the global ignore file are skipped.
    muted_repos:
        Repositories the check on commit hooks is muted for: it reports them apart from the others.
    names:
        Whether to check names in folders and in the instruction files of the user's home and session roots.
    """
    results: list[CheckResult] = []

    # CLI presence
    for cli in ("ccd", "ccr", "ccs", "ccp", "claude-code-usage", "ccst", "ccmsg"):
        results.append(check_cli_on_path(cli))

    # Environment variables
    for var, example in _ROOT_ENV_EXAMPLES.items():
        hint = (
            f'set via `export {var}="{example}"` in ~/.shellrc.d/env.sh '
            "(a plain file you create yourself — not ccl.sh, which "
            "`ccst shell install --apply` overwrites)"
        )
        results.append(check_env_dir(var, env.get(var), hint=hint))

    # settings.json validity
    results.append(check_settings_json(settings_path))

    # Hook registrations (from bundle)
    settings_data: dict[str, Any] = {}
    settings_readable = False
    if settings_path.exists():
        try:
            with settings_path.open() as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                settings_data = loaded
                settings_readable = True
        except (json.JSONDecodeError, OSError):
            pass

    # Session roots must be reachable from every session via additionalDirectories (ccd passes
    # no --add-dir). An unreadable settings.json is already reported by the check above.
    if settings_readable:
        for var in _ROOT_ENV_EXAMPLES:
            access = check_session_root_access(var, env.get(var), settings_data)
            if access is not None:
                results.append(access)

    bundle_hooks = _extract_bundle_hook_names(bundle_path)
    for hook_name in bundle_hooks:
        results.append(check_hook_registered(hook_name, settings_data))

    # ...and the reverse direction: entries for hooks that no longer exist.
    results.extend(check_no_stale_hooks(settings_data))

    if git_directory is not None:
        results.append(check_hooks_path(git_directory))
        results.extend(check_commit_hooks(env.get("CLAUDE_SESSION_TOOLS_REPO_ROOT"), muted_repos=muted_repos))
        results.extend(check_global_ignore())

    results.append(check_confirm_gate_failure_mode(settings_data))
    results.append(check_confirm_gate_tools(settings_data, env.get(GATED_TOOLS_ENV_VAR)))
    results.append(check_confirm_gate_shell_actions(settings_data))
    results.append(check_confirm_gate_remote_approval(settings_data))
    results.append(check_security_review(settings_data))
    results.append(
        check_confirm_gate_exceptions(
            settings_data, env.get(GATE_EXCEPTIONS_ENV_VAR), env.get(GATED_TOOLS_ENV_VAR)
        )
    )

    # Skill symlinks
    if skills_source_dir is not None and skills_source_dir.is_dir():
        for skill_dir in sorted(skills_source_dir.iterdir()):
            if skill_dir.is_dir() and (skill_dir / "SKILL.md").is_file():
                results.append(
                    check_skill_symlink(skill_dir.name, skill_dir, skills_target_dir)
                )
    else:
        results.append(
            CheckResult(
                name="skills:source-dir",
                status=Status.WARN,
                reason="bundled skills/ directory not found; skill checks skipped",
            )
        )

    # ...and the reverse direction: symlinks for skills that no longer exist (renamed/removed).
    # Runs regardless of whether skills_source_dir resolved above - an orphaned symlink can be
    # reported even if source discovery failed for an unrelated reason.
    results.extend(check_no_stale_skill_symlinks(skills_target_dir))

    # Bundled ccsched jobs
    from cc_session_tools.lib.scheduler import bundled_jobs

    for job in bundled_jobs.BUNDLED_CCSCHED_JOBS:
        results.append(check_ccsched_job_registered(job.job_id, expected=job))
    if self_improvement_backlog is not None:
        results.append(check_self_improvement_loop(self_improvement_backlog))

    # Data stores
    if store_paths is not None:
        results.extend(check_data_stores(store_paths))

    if claude_md_path is not None:
        results.extend(check_pdata_fixed_limits(
            claude_dir=claude_md_path.parent, skills_dir=skills_target_dir,
            projects_roots=projects_roots or [],
        ))

    # Pending legacy-data migration
    if legacy_migration_paths is not None:
        results.extend(check_pending_data_store_migration(
            legacy_migration_paths, sessions_db_path=sessions_db_path))

    # Pending ccst pdata init cutover (spec §7.1 step 7)
    if projects_roots is not None:
        results.extend(check_pending_pdata_migration(projects_roots))
        results.extend(check_pdata_projects_root(projects_roots))
        results.extend(check_pdata_store_names(projects_roots))
    if names:
        results.extend(check_names_migration())
        results.extend(check_names())

    # pdata format 4 migration, then the last persisted ccst pdata verify result per project
    # (spec §8.2) - the migration check first, since record verbs refuse until it is OK.
    if pdata_verify_projects is not None:
        results.extend(check_pdata_uuid_migration(pdata_verify_projects))
        results.extend(check_pdata_verify(pdata_verify_projects))
        results.extend(check_pm_records(pdata_verify_projects))

    # Non-absolute project_dir rows in sessions.db - the uuid-migration check runs first,
    # since project-dir-absolute's own check degrades to a WARN pointing back at it when
    # the uuid migration hasn't run yet (a pre-migration schema can't be queried the same way).
    if sessions_db_path is not None:
        legacy_sessions_pending = (
            legacy_migration_paths is not None
            and _count_legacy_sessions(
                legacy_migration_paths.tags_dir, legacy_migration_paths.mutes_file
            ) > 0
            and not _migration_recorded(sessions_db_path, _sessions_marker())
        )
        results.extend(check_sessions_uuid_migration(
            sessions_db_path, legacy_sessions_pending=legacy_sessions_pending))
        results.extend(check_sessions_project_dir_absolute(sessions_db_path))

    # Optional dependencies for claude-code-usage's reconcile / ccusage blocks
    results.append(check_bun())
    results.append(check_ccusage())

    # PyPI version check
    if not skip_pypi:
        results.append(check_pypi_version(installed_version))

    # Install-everything sync state
    results.append(
        check_install_everything_synced(installed_version, synced_version, failed_attempt)
    )
    if claude_md_path is not None:
        results.append(check_claude_md_drift(claude_md_path, sessions_db_path))
        results.extend(check_optional_claude_md_sections(claude_md_path))

    return results


def _extract_bundle_hook_names(bundle_path: Path) -> list[str]:
    """Return hook names derived from the bundle file.

    Each hook entry has a command like ``ccst hooks run <name>``; we extract
    ``<name>``.
    """
    names: list[str] = []
    if not bundle_path.exists():
        return names
    try:
        with bundle_path.open() as f:
            bundle = json.load(f)
        for _event, blocks in bundle.get("hooks", {}).items():
            for block in blocks:
                for hook_entry in block.get("hooks", []):
                    cmd = hook_entry.get("command", "")
                    prefix = "ccst hooks run "
                    if cmd.startswith(prefix):
                        name = cmd[len(prefix):].strip()
                        if name and name not in names:
                            names.append(name)
    except (json.JSONDecodeError, OSError):
        pass
    return names


def _wrap_reason(reason: str, *, indent: str = "    ") -> str:
    """Word-wrap a check's reason to the detected terminal width.

    Reasons are long free-text sentences (often 100-250+ characters, with
    embedded paths and remediation commands); printed on a single line they
    hard-wrap at the terminal edge with no continuation indent, making a
    wrapped reason indistinguishable from a new, unrelated result. Wrapping
    to the real terminal width - falling back to 80 columns for non-tty
    output (piped, redirected, or the scheduled drift-monitor job whose
    stdout is forwarded to Telegram) - and indenting every line fixes that.
    """
    return wrap_block(reason, indent=indent)


def format_results(results: list[CheckResult], *, show_all: bool = False, muted: set[str] | None = None) -> str:
    """Return a human-readable table of check results.

    By default (show_all=False) only WARN/FAIL results are printed, with a
    hint on how to see the rest — a clean machine's `ccst doctor` output is
    otherwise dozens of [OK] lines a user has to scroll past to find the one
    thing that needs attention. show_all=True reproduces the full table this
    function always printed before this parameter existed.

    A non-OK result renders as a two-line record — `[STATUS] name` on its own
    line, then the reason wrapped and indented below it — since its reason is
    the long free-text kind `_wrap_reason` exists for. OK rows (only ever
    shown via show_all) stay a single fixed-width `[OK]   name  reason` line;
    their reasons are short and there's nothing to disambiguate from a
    neighbouring result.

    A problem that *muted* covers is left out and counted; show_all=True shows it as `[MUTED]`.
    """
    if not results:
        return "(no checks ran)"
    unmuted = filter_unmuted_issues(results, muted or set())
    hidden = sum(r.status is not Status.OK for r in results) - len(unmuted)
    shown = results if show_all else unmuted
    lines = []
    if shown:
        ok_shown = [r for r in shown if r.status is Status.OK]
        name_w = max((len(r.name) for r in ok_shown), default=0)
        for r in shown:
            if r.status is Status.OK:
                lines.append(f"[{r.status.value:<4}] {r.name:<{name_w}}  {r.reason}")
            else:
                muted_one = is_muted(r, muted or set())
                lines.append(f"[MUTED] {r.name} ({r.status.value})" if muted_one else f"[{r.status.value:<4}] {r.name}")
                lines.append(_wrap_reason(r.reason))
    elif not show_all:
        lines.append(f"{len(results) - hidden} checks OK." if hidden else f"All {len(results)} checks OK.")
    if hidden and not show_all:
        lines.append(f"{hidden} muted, see `ccst doctor --list-mutes`")
    if unmuted:
        lines.append("")
        lines.append(
            wrap_block(
                "Tip: run `ccst install-everything --apply` to sync skills, hooks, shell, and CLAUDE.md",
                indent="",
            )
        )
    if not show_all:
        lines.append("\nTo see full doctor output use --all argument")
    return "\n".join(lines)


# ---------- drift monitor (ccst doctor --drift) ----------


def is_muted(result: CheckResult, muted: set[str]) -> bool:
    """Whether *muted* holds this result's name, its check, or its check for this repository or project."""
    if result.name in muted or result.check in muted:
        return True
    return result.check is not None and result.scope is not None and mute_key(result.check, result.scope) in muted


def filter_unmuted_issues(
    results: list[CheckResult], muted: set[str]
) -> list[CheckResult]:
    """Return the WARN/FAIL results that are not muted, in order."""
    return [r for r in results if r.status is not Status.OK and not is_muted(r, muted)]


def format_drift_report(unmuted: list[CheckResult], *, muted_count: int) -> str:
    """Format the drift report for the monitor job.

    Returns the empty string when there is nothing un-muted to report — the
    caller prints nothing and exits 0 in that case, so a clean run produces no
    surfaced output.
    """
    if not unmuted:
        return ""
    lines = ["ccst doctor: un-muted drift detected —"]
    for r in unmuted:
        lines.append(f"  [{r.status.value:<4}] {r.name}")
        lines.append(_wrap_reason(r.reason))
    lines.append("")
    lines.append(
        "Acknowledge an item with:  ccst doctor --mute <name>"
        f"   ({muted_count} already muted). For one repository or project only, see 'ccst doctor --help'"
    )
    return "\n".join(lines)
