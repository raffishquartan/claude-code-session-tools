from __future__ import annotations

import argparse
import os
import shlex
import sys
from datetime import datetime
from pathlib import Path

from cc_session_tools import __version__
from cc_session_tools.lib import api_keys, global_ignore, names_migration, prompts, rules
from cc_session_tools.lib.paths import SESSIONS_DIR_NAME, claude_settings_path
from cc_session_tools.lib.roots import (
    RootsConfigError,
    is_strict_root,
    load_session_roots,
    matched_session_root,
    uncovered_session_roots,
)
from cc_session_tools.lib.sessions import session_name_taken
from cc_session_tools.lib.tasklist import id_for_project


def launch_claude(cmd: list[str], env: dict[str, str]) -> None:
    """Replace the current process with `claude`. Wrapped in a function so
    tests can monkeypatch this without performing a real exec."""
    os.execvpe(cmd[0], cmd, env)


def _build_parser(api_key: bool = False) -> argparse.ArgumentParser:
    prog = "ccdapi" if api_key else "ccd"
    p = argparse.ArgumentParser(
        prog=prog,
        description="Start a new Claude Code session with a pre-created cc-sessions/ dir"
        + (", billed to a named API key." if api_key else "."),
    )
    if api_key:
        p.add_argument("-k", dest="key_label", metavar="LABEL",
                       help="Label of the API key to use (default: pick from a menu). "
                       "Must come before the tag.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--dry-run", action="store_true",
                   help="Print what ccd would do without creating dirs or launching claude.")
    p.add_argument("--force", action="store_true",
                   help="Skip root, project-name, and tag-prefix checks.")
    p.add_argument("--debug", action="store_true",
                   help="Enable debug output (also: CCX_DEBUG=1).")
    p.add_argument("tag", help="Name tag (no spaces; use dashes).")
    p.add_argument("extra", nargs=argparse.REMAINDER,
                   help="Additional args passed through to claude.")
    return p


def _describe_root(real_pwd: Path) -> str:
    """Return a human-readable description of which root the cwd matched.

    Returns a plain string so callers never need to handle errors - this is
    only used for the informational dry-run report.
    """
    try:
        roots = load_session_roots()
    except RootsConfigError:
        return "none (roots not configured)"
    root = matched_session_root(real_pwd, roots)
    if root is None:
        return "none"
    if is_strict_root(root):
        return f"PROJ_ROOT ({root})"
    return f"REPO_ROOT ({root})"


def _print_dry_run_report(
    real_pwd: Path,
    tag: str,
    raw_tag: str,
    session_name: str,
    session_dir: Path,
    task_list_id: str | None,
    force: bool,
    validation_ok: bool,
    validation_errors: list[str],
    cmd: list[str],
    key_label: str | None = None,
    api_key_mode: bool = False,
) -> None:
    """Print the YAML-ish dry-run report to stdout."""
    root_desc = _describe_root(real_pwd)

    if not validation_ok:
        validation_str = "\n".join(f"  - {e}" for e in validation_errors)
    else:
        validation_str = "ok"

    levenshtein_note = ""
    if tag != raw_tag:
        levenshtein_note = f" (Levenshtein correction would have prompted: raw={raw_tag!r})"

    print("ccd dry-run:")
    print(f"  cwd: {real_pwd}")
    print(f"  tree_root / proj_root: {root_desc}")
    print(f"  tag: {tag}{levenshtein_note}")
    print(f"  session_name: {session_name}")
    print(f"  session_dir: {session_dir}")
    print(f"  task_list_id: {task_list_id if task_list_id is not None else '(none)'}")
    print(f"  force: {str(force).lower()}")
    if validation_ok:
        print("  validation: ok")
    else:
        print("  validation:")
        for e in validation_errors:
            print("    - " + e.replace("\n", "\n      "))
    if api_key_mode:
        print(f"  api_key_label: {key_label or '(chosen at launch)'}")
    print(f"  launch_command: {shlex.join(cmd)}")


def main(
    argv: list[str] | None = None, *, api_key: bool = False, now: datetime | None = None
) -> int:
    args = _build_parser(api_key).parse_args(argv)
    prog = "ccdapi" if api_key else "ccd"

    # With -k the label is validated up front; without it the menu waits until every other check
    # has passed (see below), so a bad tag or a dry run never prompts for a key.
    keys: dict[str, str] = {}
    key_label: str | None = None
    if api_key:
        try:
            keys = api_keys.load_keys()
            if args.key_label is not None:
                api_keys.validate_label(keys, args.key_label)
                key_label = args.key_label
        except api_keys.ApiKeysError as err:
            print(f"{prog}: {err}", file=sys.stderr)
            return 1

    if args.debug:
        os.environ["CCX_DEBUG"] = "1"
    from cc_session_tools.lib.debug import debug

    real_pwd = Path.cwd().resolve()

    # In dry-run mode, skip the interactive Levenshtein/missing-prefix prompts.
    # We note whether a prompt WOULD have fired, but we do not ask the user.
    raw_tag = args.tag
    tag = raw_tag
    if not args.dry_run and not args.force:
        tag = prompts.maybe_correct_tag(real_pwd, tag)

    # Validate tag/cwd via shared rules (on the possibly-corrected tag).
    ok, errors = rules.check_session_init(real_pwd, tag, force=args.force)

    date_str = (now or datetime.now()).strftime("%Y%m%d")
    session_name = f"{date_str}-{tag}"
    session_dir = real_pwd / SESSIONS_DIR_NAME / session_name

    cmd = [
        "claude",
        "-n", session_name,
        "--remote-control", session_name,
        *(args.extra or []),
    ]

    if args.dry_run:
        # Derive task_list_id without modifying env (dry-run is read-only).
        # id_for_project returns None (not raises) when cwd is outside all roots.
        try:
            task_list_id: str | None = id_for_project(real_pwd)
        except RootsConfigError:
            task_list_id = None
        _print_dry_run_report(
            real_pwd=real_pwd,
            tag=tag,
            raw_tag=raw_tag,
            session_name=session_name,
            session_dir=session_dir,
            task_list_id=task_list_id,
            force=args.force,
            validation_ok=ok,
            validation_errors=errors,
            cmd=cmd,
            key_label=key_label,
            api_key_mode=api_key,
        )
        return 0

    if not ok:
        print(f"{prog}: validation failed:", file=sys.stderr)
        for e in errors:
            for line in e.splitlines():
                print(f"  {line}", file=sys.stderr)
        if not args.force:
            print("  (use --force to bypass root and strict-root checks)",
                  file=sys.stderr)
        return 1

    debug(f"tag: {tag!r}")
    debug(f"session_dir: {session_dir}")

    # A leftover session_dir is only a blocker if it belongs to a session that
    # actually received user input. A session that never started (e.g. claude
    # aborted on a malformed settings.json, so no transcript exists) or that
    # started but got no typed messages leaves behind only the empty scaffold
    # dirs - that is safe to reuse, and reusing it is the ONLY way to recover,
    # since ccr cannot resume a transcript that was never created.
    if session_name_taken(real_pwd, session_name):
        print(
            f"{prog}: session '{session_name}' already started today in this directory.",
            file=sys.stderr,
        )
        print(f"{prog}:   existing: {session_dir}", file=sys.stderr)
        print(
            f"{prog}: Use a different name tag, or '{prog.replace('ccd', 'ccr')} {tag}' to resume "
            "the existing one.",
            file=sys.stderr,
        )
        return 1

    if session_dir.exists():
        debug(f"reusing empty session dir: {session_dir}")

    if api_key and key_label is None:
        try:
            key_label = api_keys.choose_label(keys)
        except api_keys.ApiKeysError as err:
            print(f"{prog}: {err}", file=sys.stderr)
            return 1
        if key_label is None:
            return 0

    for root in uncovered_session_roots(claude_settings_path()):
        print(
            f"{prog}: note: {root} is not under any permissions.additionalDirectories entry in "
            "~/.claude/settings.json; sessions will be asked for permission to reach sibling "
            "projects. Add it (or a parent such as your home directory) there, or run 'ccst doctor'.",
            file=sys.stderr,
        )

    names_migration.automatic()  # before the session starts to use the records

    (session_dir / "working").mkdir(parents=True, exist_ok=True)
    (session_dir / "out").mkdir(parents=True, exist_ok=True)

    if global_ignore.notes_not_ignored(real_pwd):
        print(
            f"{prog}: note: git does not ignore {SESSIONS_DIR_NAME}/ here, so session notes can be committed by accident. Fix: "
            f"`ccst git-ignore install --apply` (for every repository), or add the line {SESSIONS_DIR_NAME}/ to this one's .gitignore.",
            file=sys.stderr,
        )

    # No sessions.db row is written here: as of 3.0.0 a row's primary key includes the
    # session's real uuid, which Claude Code only assigns after this process execs into
    # `claude` below - ccd has no uuid to write yet. The SessionStart hook
    # (hooks/session_tag.py) is the sole writer of the first row for a new session; if
    # hooks are disabled/broken, the session simply does not appear in ccl/ccs until that
    # is fixed, rather than this call inserting a row under a synthetic placeholder uuid
    # that would risk becoming a phantom fork later (see design.md Decision 7 in
    # openspec/changes/release-3-0-0/, and cc-sessions/20260905-fork-disambiguation-impl-3-0-0/
    # for the discussion of dropping this safety net).

    # Build env for the SessionStart hook + task list. Drop any inherited
    # CLAUDE_CODE_TASK_LIST_ID so the new one (or absence of one) is authoritative.
    env = os.environ.copy()
    env.pop("CLAUDE_CODE_TASK_LIST_ID", None)
    env["CLD_SESSION_TAG"] = tag
    env["CLD_SESSION_DIR"] = str(session_dir)
    env["CLD_SESSION_MODE"] = "new"
    # Claude Code >=2.1.233 hides TodoWrite/TaskCreate/TaskGet/TaskUpdate/TaskList
    # on Opus 4.8, Sonnet 5, Fable 5, Mythos 5+ unless this is set, regardless of
    # whether a task list ID resolves below.
    env["CLAUDE_CODE_ENABLE_TODO_TOOLS"] = "1"
    if key_label is not None:
        api_keys.with_api_key(env, keys[key_label])
    try:
        task_list_id = id_for_project(real_pwd)
    except RootsConfigError:
        task_list_id = None
    if task_list_id is not None:
        env["CLAUDE_CODE_TASK_LIST_ID"] = task_list_id

    # Chdir to the resolved project path so Claude Code records its
    # ~/.claude/projects/<encoded-cwd>/ key against the canonical, symlink-
    # resolved path. Matches the original bash ccd's `cd "$real_pwd"` step.
    debug(f"launching: {cmd}")
    os.chdir(real_pwd)
    launch_claude(cmd, env)
    return 0


def main_api(argv: list[str] | None = None) -> int:
    return main(argv, api_key=True)


if __name__ == "__main__":
    sys.exit(main())
