from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from cc_session_tools import __version__
from cc_session_tools.lib import api_keys, names_migration
from cc_session_tools.lib.claude_flags import get_claude_flags
from cc_session_tools.lib.roots import load_session_roots
from cc_session_tools.lib.sessions import SESSION_FULL_RE, SessionMatch, find_all_jsonls_for_session, find_matching_sessions, find_orphan_transcripts, session_tag
from cc_session_tools.lib.tasklist import id_for_project


def _format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB"):
        if size < 1024 or unit == "MB":
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}GB"


def _warn_if_fragment_matches_corrupted_row(fragment: str) -> None:
    """Print a stderr diagnostic when `fragment` matches a sessions.db row whose project_dir
    is non-absolute. Such a row is invisible to every lookup path here — the exact-match fast
    path and find_matching_sessions both filter by root, and find_orphan_transcripts skips it
    because its cc-sessions/<name>/ directory already exists on disk — so without this it reads
    as an ordinary "not found" rather than a fixable data problem. Called unconditionally
    whenever `matches` is computed, not only when it's empty, so a corrupted sibling of a
    resumable match is still surfaced. Mirrors ccs.py's _warn_if_corrupted_rows_present."""
    from cc_session_tools.lib import sessions_repair

    corrupted = [
        row for row in sessions_repair.find_non_absolute_rows()
        if fragment in row.basename
    ]
    if corrupted:
        names = ", ".join(row.basename for row in corrupted)
        print(
            f"ccr: {len(corrupted)} session(s) matching '{fragment}' have an invalid "
            f"(non-absolute) project_dir and can't be resumed by name: {names} — run "
            "'ccst repair sessions --dry-run' to see them, then --execute to fix.",
            file=sys.stderr,
        )


def _pick_duplicate_transcript(basename: str, candidates: list[Path]) -> Path | None:
    """Multiple JSONL transcripts share one session tag - e.g. hitting Ctrl-L
    twice mid-session clears one copy while `claude --resume` still lists it
    alongside the original. Ask which one to resume rather than silently
    picking whichever the filesystem/DB happens to return first."""
    candidates = sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)
    if not sys.stdin.isatty() or len(candidates) > 10:
        chosen = candidates[0]
        mtime = datetime.fromtimestamp(chosen.stat().st_mtime)
        print(
            f"ccr: warning: {len(candidates)} transcripts share the session tag "
            f"'{basename}'; resuming the most recently updated one "
            f"(updated {mtime:%Y-%m-%d %H:%M}). Run ccr interactively to pick "
            "a different one.",
            file=sys.stderr,
        )
        return chosen
    print(f"Multiple transcripts share the session tag '{basename}':")
    from cc_session_tools.lib.picker import pick_from_list
    labels = [
        f"{_format_size(p.stat().st_size)}, updated "
        f"{datetime.fromtimestamp(p.stat().st_mtime):%Y-%m-%d %H:%M} ({p.stem})"
        for p in candidates
    ]
    idx = pick_from_list(labels)
    if idx is None:
        return None
    return candidates[idx]


def launch_claude_resume(cmd: list[str], env: dict[str, str], cwd: Path | None = None) -> None:
    """Replace the current process with `claude --resume`. Wrapped so tests
    can monkeypatch this without performing a real exec."""
    if cwd is not None:
        os.chdir(cwd)
    os.execvpe(cmd[0], cmd, env)


def _build_parser(api_key: bool = False) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ccrapi" if api_key else "ccr",
        description="Resume a Claude Code session by name-tag fragment"
        + (", billed to a named API key." if api_key else "."),
    )
    if api_key:
        p.add_argument("-k", dest="key_label", metavar="LABEL",
                       help="Label of the API key to use (default: pick from a menu).")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("fragment", help="Substring to match against session basenames.")
    p.add_argument("--debug", action="store_true",
                   help="Enable debug output (also: CCX_DEBUG=1).")
    p.add_argument(
        "--include-orphans",
        action="store_true",
        help=(
            "Also search for orphan transcripts: sessions whose JSONL transcript "
            "exists in ~/.claude/projects/ but have no cc-sessions/ directory on disk."
        ),
    )
    return p


def main(argv: list[str] | None = None, *, api_key: bool = False) -> int:
    args, remainder = _build_parser(api_key).parse_known_args(argv)

    keys: dict[str, str] = {}
    if api_key:
        try:
            keys = api_keys.load_keys()
            if args.key_label is not None:
                api_keys.validate_label(keys, args.key_label)
        except api_keys.ApiKeysError as e:
            print(f"ccrapi: {e}", file=sys.stderr)
            return 1

    if args.debug:
        os.environ["CCX_DEBUG"] = "1"
    from cc_session_tools.lib.debug import debug

    roots = load_session_roots()

    # Exact-match fast-path: if fragment looks like a full basename, try a
    # direct sessions.db lookup before falling back to substring search. This
    # prevents "20260504-foo" from being treated as ambiguous when
    # "20260504-foo-bar" also exists.
    exact_match: SessionMatch | None = None
    if SESSION_FULL_RE.fullmatch(args.fragment):
        from cc_session_tools.lib import sessions_db
        for row in sessions_db.find_exact(args.fragment):
            if row.project_dir.parent in roots:
                exact_match = SessionMatch(
                    basename=row.basename,
                    project_dir=row.project_dir,
                    session_dir=row.project_dir / "cc-sessions" / row.basename,
                )
                break

    matches = [exact_match] if exact_match else find_matching_sessions(args.fragment, roots)
    if not exact_match and args.include_orphans:
        orphans = find_orphan_transcripts(args.fragment, roots)
        # De-duplicate: skip orphans whose basename already appears in on-disk matches.
        on_disk_basenames = {m.basename for m in matches}
        matches.extend(o for o in orphans if o.basename not in on_disk_basenames)
    debug(f"fragment: {args.fragment!r}")
    debug(f"matches: {[m.basename for m in matches]}")
    _warn_if_fragment_matches_corrupted_row(args.fragment)

    if not matches:
        print(f"ccr: no sessions match '{args.fragment}'", file=sys.stderr)
        return 1

    if len(matches) > 1:
        if len(matches) <= 10 and sys.stdin.isatty():
            from cc_session_tools.lib.picker import pick_from_list
            from cc_session_tools.lib.sessions import session_start_date
            matches.sort(key=lambda x: session_start_date(x.basename) or "", reverse=True)
            labels = [
                f"{'[orphan] ' if m.is_orphan else ''}{m.basename} ({m.project_dir})"
                for m in matches
            ]
            idx = pick_from_list(labels)
            if idx is None:
                return 0
            m = matches[idx]
            # Fall through to single-match resume logic below
        else:
            print("Multiple sessions match that name tag fragment:")
            for m in matches:
                prefix = "[orphan] " if m.is_orphan else ""
                print(f"  {prefix}{m.basename} ({m.project_dir})")
            print(
                "Please re-run ccr with an unambiguous fragment of the name tag "
                "of the session you want to resume."
            )
            return 0
    else:
        m = matches[0]

    # single match (or picker selection) - variable m is set above
    if m.is_orphan:
        print(
            f"ccr: warning: no on-disk session directory for '{m.basename}' "
            f"(orphan transcript only)",
            file=sys.stderr,
        )
    elif not m.session_dir.is_dir():
        print(
            f"ccr: session directory for '{m.basename}' no longer exists on disk "
            "(stale sessions.db entry). Run 'ccst sessions migrate' to resync, or "
            "pass --include-orphans if a transcript may still be resumable.",
            file=sys.stderr,
        )
        return 1

    tag = session_tag(m.basename)
    if tag is None:
        # Should not happen because find_matching_sessions only returns
        # basenames that match SESSION_BASENAME_RE, but fall back gracefully.
        tag = m.basename

    # Fail fast with a clear message when claude is not on PATH.
    if not shutil.which("claude"):
        print(
            "ccr: 'claude' not found on PATH - is Claude Code installed?",
            file=sys.stderr,
        )
        return 1

    # Validate and pass through any extra flags from remainder.
    # Long flags (--foo) are checked against claude's known flags.
    # Short flags (-f) pass through without validation.
    if remainder:
        valid_flags = get_claude_flags()
        for arg in remainder:
            if arg.startswith("--"):
                flag_name = arg.split("=")[0]
                if flag_name not in valid_flags:
                    print(
                        f"ccr: unknown flag '{arg}'; not a recognised claude option",
                        file=sys.stderr,
                    )
                    return 1

    env = os.environ.copy()
    if api_key:
        try:
            key_label = args.key_label or api_keys.choose_label(keys)
        except api_keys.ApiKeysError as e:
            print(f"ccrapi: {e}", file=sys.stderr)
            return 1
        if key_label is None:
            return 0
        api_keys.with_api_key(env, keys[key_label])
    env.pop("CLAUDE_CODE_TASK_LIST_ID", None)
    env["CLD_SESSION_TAG"] = tag
    env["CLD_SESSION_DIR"] = str(m.session_dir)
    env["CLD_SESSION_MODE"] = "resume"
    # Claude Code >=2.1.233 hides TodoWrite/TaskCreate/TaskGet/TaskUpdate/TaskList
    # on Opus 4.8, Sonnet 5, Fable 5, Mythos 5+ unless this is set, regardless of
    # whether a task list ID resolves below.
    env["CLAUDE_CODE_ENABLE_TODO_TOOLS"] = "1"
    task_list_id = id_for_project(m.project_dir)
    if task_list_id is not None:
        env["CLAUDE_CODE_TASK_LIST_ID"] = task_list_id

    # Prefer UUID-based resume: works even when the jsonl custom-title still
    # has the old name (e.g. after a rename before /rename updates the title).
    # --remote-control always uses the directory basename for session-tag context.
    resume_arg = m.basename
    if not m.is_orphan:
        candidates = find_all_jsonls_for_session(m.basename, m.project_dir)
        if len(candidates) == 1:
            resume_arg = candidates[0].stem  # UUID
        elif len(candidates) > 1:
            chosen = _pick_duplicate_transcript(m.basename, candidates)
            if chosen is None:
                return 0
            resume_arg = chosen.stem
        else:
            debug(f"could not locate jsonl for {m.basename!r}; falling back to name-based resume")

    cmd = [
        "claude",
        "--resume", resume_arg,
        "--remote-control", m.basename,
    ]
    if remainder:
        cmd.extend(remainder)
    names_migration.automatic()  # before the session starts to use the records
    debug(f"resuming: {m.basename} in {m.project_dir}")
    launch_claude_resume(cmd, env, cwd=m.project_dir)
    return 0


def main_api(argv: list[str] | None = None) -> int:
    return main(argv, api_key=True)


if __name__ == "__main__":
    sys.exit(main())
