from __future__ import annotations

import argparse
import datetime
import difflib
import os
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from cc_session_tools import __version__
from cc_session_tools.lib import sessions_db
from cc_session_tools.lib import session_query
from cc_session_tools.lib.roots import RootsConfigError, load_session_roots
from cc_session_tools.lib.session_records import COUNT_FIELDS, FIELDS, SessionRecord, group, group_fields
from cc_session_tools.lib.sessions import (
    enumerate_session_files,
    grep_files,
    session_is_empty_safe,
    session_start_date,
    transcript_dir_for_project,
)

# Sentinel used to distinguish "flag present with no value" from "no flag given".
_NO_VALUE: str = "\x00_NO_VALUE_\x00"


def _is_hook_session(basename: str) -> bool:
    from cc_session_tools.lib.sessions import session_tag
    tag = session_tag(basename)
    return tag is not None and "hook" in tag.lower()


def _parse_since_to_yyyymmdd(raw: str) -> str | None:
    """Parse --since value to YYYYMMDD string.

    Accepted formats (in order of attempt):
      - YYYYMMDD        (legacy, kept for backward compat)
      - YYYY-MM-DD      (ISO date)
      - YYYY-MM-DDTHH:MM
      - YYYY-MM-DDTHH:MM:SS

    The hour/minute/second are ignored: only the date portion is used for
    comparison against session start dates (which are stored as YYYYMMDD
    derived from the session basename, so any time on --since is treated
    as 'session start date >= the date portion of --since').

    Returns the YYYYMMDD string on success, None on failure.
    """
    _FORMATS = ["%Y%m%d", "%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"]
    for fmt in _FORMATS:
        try:
            dt = datetime.datetime.strptime(raw, fmt)
            return dt.strftime("%Y%m%d")
        except ValueError:
            continue
    return None


def _parse_date_filter(args) -> tuple[str | None, str | None] | None:
    """Return (since_key, before_key) in YYYYMMDD format, or None on parse error."""
    since: str | None = None
    before: str | None = None
    if args.days is not None:
        cutoff = datetime.date.today() - datetime.timedelta(days=args.days)
        since = cutoff.strftime("%Y%m%d")
    if args.since is not None:
        result = _parse_since_to_yyyymmdd(args.since)
        if result is None:
            print(
                f"ccs: invalid date '{args.since}' "
                "(expected YYYYMMDD, YYYY-MM-DD, or YYYY-MM-DDTHH:MM[:SS])",
                file=sys.stderr,
            )
            return None
        since = result
    if args.before is not None:
        try:
            datetime.datetime.strptime(args.before, "%Y%m%d")
        except ValueError:
            print(f"ccs: invalid date '{args.before}' (expected YYYYMMDD)", file=sys.stderr)
            return None
        before = args.before
    return since, before


@dataclass
class _Result:
    date_key: str
    basename: str
    project_dir: Path
    context_lines: list[str]
    scope: str = "name"  # one of: "name", "contents", "messages"
    update_mtime: float = 0.0  # epoch seconds; 0 = not yet computed
    opened_mtime: float = 0.0  # epoch seconds; 0 = .last-opened absent
    active_mtime: float = 0.0  # epoch seconds; 0 = .last-active absent


def _get_session_update_mtime(session_dir: Path) -> float:
    """Return the newest file-mtime inside session_dir (recursive), falling
    back to the directory's own mtime when no files exist."""
    best = 0.0
    try:
        for p in session_dir.rglob("*"):
            if p.is_file():
                try:
                    m = p.stat().st_mtime
                    if m > best:
                        best = m
                except OSError:
                    pass
        if best == 0.0:
            best = session_dir.stat().st_mtime
    except OSError:
        pass
    return best


def _format_update_dt(mtime: float) -> str:
    """Format an epoch-seconds mtime as 'YYYY-MM-DD HH:MM' in local time."""
    if mtime == 0.0:
        return "unknown"
    return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")


def _format_sentinel_dt(mtime: float, label: str) -> str:
    """Format sentinel mtime with label; returns '(never)' when mtime is 0.0."""
    if mtime == 0.0:
        return f"{label}: (never)"
    dt = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
    return f"{label}: {dt}"


def _fork_detail_line(row: sessions_db.SessionRow, proj: Path, *, label: str) -> str:
    """One fork's disambiguation detail line: its uuid (short prefix), its own
    opened/active timestamp, and its own transcript size - sourced from THIS fork's
    <uuid>.jsonl under ~/.claude/projects/<encoded proj>/, never the shared
    cc-sessions/<basename>/ directory two forks have in common. This is the crux of the
    fork-disambiguation feature: without per-uuid size/mtime, two forks would still look
    identical (see docs/fork-disambiguation-spec.md's read-path design)."""
    mtime = row.last_opened if label == "opened" else row.last_active
    dt_str = _format_sentinel_dt(mtime, label)
    jsonl = transcript_dir_for_project(proj) / f"{row.uuid}.jsonl"
    try:
        size_str = _format_size(jsonl.stat().st_size)
    except OSError:
        # GC'd, or deleted by the delete-sessions/clean-hook-sessions skills - the row
        # persists but the file backing it does not (design.md Decision 13).
        size_str = "(transcript missing)"
    return f"[{row.uuid[:8]}] {dt_str}  size={size_str}"


_EPILOG = """\
Examples:
  ccs                              # list all sessions in current project
  ccs --global                     # list all sessions across configured roots
  ccs --order-by update            # list all, most recently touched first
  ccs --order-by update --global   # same, across all configured roots
  ccs flaky                        # name search in current project
  ccs "GraphQL retry" --contents --global   # full-text search everywhere
  ccs --emptiness only             # only sessions you never typed in
  ccs --global --where '(name:api OR name:web) AND content:"roll back" AND msgs:>10'
  ccs --global --days 30 --records csv --group-by path   # sessions and tokens per project
  ccs --global --order-by active --limit 5   # 5 most recently active, everywhere
                                    # (in a plain search, -n/--limit requires --order-by opened
                                    #  or active - see the -n/--limit help above)
"""


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ccs",
        description="Search Claude Code sessions by name/date or file contents.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_EPILOG,
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    # Positional query is optional; omitting it (with no scope flags) enters list mode.
    p.add_argument(
        "query",
        nargs="?",
        default=None,
        help=(
            "Substring to match against session names (default) or contents. "
            "Omit entirely (with no --name/--contents/--messages) to list all sessions."
        ),
    )

    # --- Scope group ---
    scope_grp = p.add_argument_group("Scope")
    scope_grp.add_argument("--global", dest="do_global", action="store_true",
                           help="Search all sessions on this machine, not just the current "
                                "directory. Required outside a directory with a known "
                                "cc-sessions/ (otherwise: 'no cc-sessions/ in current directory').")
    scope_grp.add_argument("--local", action="store_true",
                           help="Search only current directory's sessions "
                                "(overrides CCS_DEFAULT_GLOBAL=1).")

    # --- Search mode group ---
    mode_grp = p.add_argument_group("Search mode")
    # Each takes an optional value (nargs="?").
    # When the flag is present without a value, const=_NO_VALUE signals "use positional".
    mode_grp.add_argument(
        "--name",
        nargs="?",
        const=_NO_VALUE,
        default=None,
        metavar="QUERY",
        help=(
            "Search session basenames. If QUERY is omitted, uses the positional query. "
            "This is the default scope when no scope flag is given."
        ),
    )
    mode_grp.add_argument(
        "--contents",
        nargs="?",
        const=_NO_VALUE,
        default=None,
        metavar="QUERY",
        help=(
            "Search files under cc-sessions/<session>/working/ and out/ only. "
            "If QUERY is omitted, uses the positional query."
        ),
    )
    mode_grp.add_argument(
        "--messages",
        nargs="?",
        const=_NO_VALUE,
        default=None,
        metavar="QUERY",
        help=(
            "Search JSONL transcript file(s) under "
            "~/.claude/projects/<encoded-cwd>/*.jsonl. "
            "If QUERY is omitted, uses the positional query."
        ),
    )

    mode_grp.add_argument(
        "--where",
        metavar="EXPR",
        help=(
            "Search with an expression: terms joined by AND, OR, NOT and ( ). "
            "Text terms: name:, path:, machine:, model: (contain the text), uuid: (starts with it), "
            "content: (a message, tool output, or a file in working/ or out/ contains it). Quote text with spaces. "
            f"Number terms, such as msgs:>10 or kb:<=100: {', '.join(COUNT_FIELDS)}. "
            "A word on its own searches names. Not with a query, --name, --contents or --messages."
        ),
    )

    # --- Filter group ---
    filter_grp = p.add_argument_group("Filter")
    filter_grp.add_argument(
        "--since",
        metavar="DATE",
        help=(
            "Include only sessions started on or after this date. "
            "Accepted: YYYYMMDD (legacy), YYYY-MM-DD, YYYY-MM-DDTHH:MM, YYYY-MM-DDTHH:MM:SS. "
            "Time portion is ignored."
        ),
    )
    filter_grp.add_argument("--before", metavar="YYYYMMDD",
                            help="Include only sessions started before this date (YYYYMMDD).")
    filter_grp.add_argument("--days", type=int, metavar="N",
                            help="Include only sessions started within the last N days.")
    filter_grp.add_argument(
        "--exclude-hooks",
        action="store_true",
        help="Exclude sessions whose tag contains 'hook' (e.g. hook-security-check sessions).",
    )
    filter_grp.add_argument(
        "--emptiness",
        choices=["only", "exclude", "any"],
        default="any",
        metavar="{only,exclude,any}",
        help=(
            "Filter by session emptiness (default: any). "
            "'only' = sessions with no user-typed messages; "
            "'exclude' = sessions that have at least one user-typed message; "
            "'any' = no filter."
        ),
    )

    # --- Output group ---
    out_grp = p.add_argument_group("Output")
    fmt = out_grp.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true",
                     help="Output results as a JSON array.")
    fmt.add_argument("--null", action="store_true",
                     help="Output null-delimited basenames (for xargs -0).")
    fmt.add_argument(
        "--records",
        choices=["json", "csv"],
        help="Output one full record per session: names, times, message, tool and token counts, models.",
    )
    out_grp.add_argument(
        "--group-by",
        choices=FIELDS,
        metavar="FIELD",
        help=f"With --records: one row per value of FIELD with totals, most sessions first. Fields: {', '.join(FIELDS)}.",
    )
    out_grp.add_argument(
        "--order-by",
        choices=["start", "update", "opened", "active"],
        type=lambda v: "update" if v == "updated" else v,
        default=None,
        metavar="{start,update,opened,active}",
        dest="order_by",
        help=(
            "Primary sort order. "
            "'start' = newest-first by session start date (same as --sort datetime). "
            "'update' (alias 'updated') = newest-first by last file modification time; also prints "
            "the update datetime after each session name. "
            "'opened' = newest-first by last ccd/ccr invocation; also prints timestamp. "
            "'active' = newest-first by last Claude response; also prints timestamp. "
            "Overrides --sort when given."
        ),
    )
    out_grp.add_argument(
        "-n", "--limit", type=int, default=None, metavar="N",
        help="show only the first N sessions in the chosen order. In list mode works with "
             "every --order-by (opened/active push it down as an indexed SQL LIMIT, applied "
             "before --emptiness/--since/--before/--days/--exclude-hooks filters); in a search it requires "
             "--order-by opened or active; with --where or --records it works with every order, after the filters",
    )
    out_grp.add_argument(
        "--sort",
        choices=["datetime", "alpha"],
        default=None,
        help=(
            "Sort order for results (default: datetime). "
            "'datetime' = newest first by session start date. "
            "'alpha' = ascending alphabetical by session basename. "
            "Overridden by --order-by when given."
        ),
    )

    # --- Performance group ---
    perf_grp = p.add_argument_group("Performance")
    perf_grp.add_argument("--max-file-size", type=float, default=10.0, metavar="MB",
                          help="Skip files larger than this many MB (default: 10).")
    perf_grp.add_argument("--workers", type=int, default=0, metavar="N",
                          help="Parallel grep workers for the per-session fallback path "
                               "(default: number of CPU cores). Ignored when rg is available.")

    # --- Debug group ---
    debug_grp = p.add_argument_group("Debug")
    debug_grp.add_argument("--debug", action="store_true",
                           help="Enable debug output (also: CCX_DEBUG=1).")

    return p


_LIST_MODE = "__list__"  # Sentinel value for scope_queries when in list mode.


def _resolve_scope_queries(args) -> dict[str, str | None] | None:
    """Resolve scope flags to a dict mapping scope name -> query string.

    Returns None if resolution fails (missing query for a scope). Prints a
    clear error message before returning None in that case.

    Possible scopes: "name", "contents", "messages", or list mode.

    Logic:
      - If no scope flag is given AND no positional query → list mode: {_LIST_MODE: None}.
      - If no scope flag is given AND positional query → {"name": positional_query} (legacy).
      - If scope flags are given:
        - Flag with explicit value: use that value for this scope.
        - Flag with no value (const=_NO_VALUE): use positional query.
        - If positional is also None and any scope needs it → error.
    """
    flag_map = {
        "name": args.name,
        "contents": args.contents,
        "messages": args.messages,
    }
    active_scopes = {k: v for k, v in flag_map.items() if v is not None}

    if not active_scopes:
        # No scope flags given.
        if args.query is None:
            # No query either → list mode.
            return {_LIST_MODE: None}
        return {"name": args.query}

    # One or more scope flags given. Resolve each.
    resolved: dict[str, str | None] = {}
    for scope, val in active_scopes.items():
        if val == _NO_VALUE:
            # Flag given without its own value → use positional.
            if args.query is None:
                print(
                    f"ccs: error: --{scope} was given without a query value "
                    "and no positional query was provided.\n"
                    "Usage: ccs <query> --{scope}  OR  ccs --{scope} <query-value>",
                    file=sys.stderr,
                )
                return None
            resolved[scope] = args.query
        else:
            resolved[scope] = val

    return resolved


def _sort_results(
    results: list[_Result],
    sort: str,
    order_by: str | None = None,
) -> list[_Result]:
    """Sort results and return list.

    ``order_by`` overrides ``sort`` when given:
      - 'update' = newest-first by update_mtime (must be pre-populated).
      - 'start'  = newest-first by start date (same as sort='datetime').
    ``sort`` choices: 'datetime' (newest first), 'alpha' (ascending basename).
    """
    if order_by == "update":
        results.sort(key=lambda r: r.update_mtime, reverse=True)
    elif order_by == "opened":
        results.sort(key=lambda r: r.opened_mtime, reverse=True)
    elif order_by == "active":
        results.sort(key=lambda r: r.active_mtime, reverse=True)
    elif order_by == "start" or sort == "datetime":
        results.sort(key=lambda r: r.date_key, reverse=True)
    else:
        results.sort(key=lambda r: r.basename)
    return results


_SENTINEL_TO_COLUMN = {"opened": "last_opened", "active": "last_active"}


def _collect_session_rows(
    do_global: bool, *, order_by: str | None = None, limit: int | None = None
) -> list["sessions_db.SessionRow"]:
    """Return sessions.db rows for the search scope. Replaces the old
    O(roots x projects x sessions) filesystem walk (_collect_pairs +
    iter_sessions) with one indexed query.

    order_by/limit push an indexed ORDER BY ... LIMIT into SQL (see
    sessions_db.list_sessions) when order_by is a DB-backed column - this is
    what makes "most recent N" an O(log n) lookup, not a fetch-everything-then-
    slice. For --global, the root filter is applied after the DB query — see
    _fetch_global_limited() for how the limit case stays correct despite that,
    and _warn_if_corrupted_rows_present() for the stderr diagnostic printed
    whenever a non-absolute project_dir row is found and omitted.

    `order_by` uses ccs's flag vocabulary ("opened"/"active"); it is mapped
    here to the sessions.db column names ("last_opened"/"last_active").
    """
    db_order_by = _SENTINEL_TO_COLUMN.get(order_by) if order_by else None
    db_limit = limit if db_order_by else None

    if do_global:
        try:
            roots = load_session_roots()
        except RootsConfigError as e:
            print(str(e), file=sys.stderr)
            sys.exit(1)
        if db_limit is None or db_order_by is None:
            rows = sessions_db.list_sessions(order_by=db_order_by, limit=None)
            _warn_if_corrupted_rows_present(rows)
            return [r for r in rows if r.project_dir.parent in roots]
        return _fetch_global_limited(roots, db_order_by, db_limit)

    cwd = Path.cwd().resolve()
    return sessions_db.list_sessions(
        project_dir=cwd, order_by=db_order_by, limit=db_limit
    )


_GLOBAL_LIMIT_GROWTH_FACTOR = 4


def _warn_if_corrupted_rows_present(rows: list["sessions_db.SessionRow"]) -> None:
    """Print a visible (user- and Claude-Code-visible, via stderr) heads-up when any fetched
    row has a non-absolute project_dir — these are the specific rows `ccst repair sessions`
    can fix, as opposed to ordinary out-of-root rows (a project simply not under a configured
    root), which are normal scoping and not flagged."""
    corrupted = sum(1 for r in rows if not r.project_dir.is_absolute())
    if corrupted:
        print(
            f"ccs: {corrupted} session(s) in sessions.db have an invalid (non-absolute) "
            "project_dir and are missing from this --global listing — run "
            "'ccst repair sessions --dry-run' to see them, then --execute to fix.",
            file=sys.stderr,
        )


def _fetch_global_limited(
    roots: list[Path], db_order_by: str, db_limit: int
) -> list["sessions_db.SessionRow"]:
    """Fetch the db_limit most-recent in-root rows for --global.

    A plain `ORDER BY ... LIMIT db_limit` applied before the root filter can
    starve the result: any out-of-root (or corrupted — see
    _warn_if_corrupted_rows_present) row sitting ahead of a legitimate one in
    last_active/last_opened order consumes a LIMIT slot that never gets
    root-filtered back in. Grow the DB-side fetch window geometrically until
    either db_limit in-root rows have survived the filter or the table is
    exhausted (`len(rows) < fetch` signals exhaustion) — this keeps the
    common case (most rows are in-root) at one query while staying correct
    when it isn't. The corrupted-row warning fires once, on the final fetch.
    """
    fetch = db_limit
    while True:
        rows = sessions_db.list_sessions(order_by=db_order_by, limit=fetch)
        filtered = [r for r in rows if r.project_dir.parent in roots]
        if len(filtered) >= db_limit or len(rows) < fetch:
            _warn_if_corrupted_rows_present(rows)
            return filtered[:db_limit]
        fetch *= _GLOBAL_LIMIT_GROWTH_FACTOR


def _display_path(p: Path) -> str:
    home = Path.home()
    try:
        rel = p.relative_to(home)
    except ValueError:
        return str(p)
    return f"~/{rel}"


def _osc8_link(text: str, path: Path) -> str:
    uri = path.as_uri()
    return f"\033]8;;{uri}\033\\{text}\033]8;;\033\\"


def _maybe_link(text: str, path: Path) -> str:
    if (
        sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM") != "dumb"
    ):
        return _osc8_link(text, path)
    return text


def _format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.1f} GB"


def _format_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{int(seconds * 1000)}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    if seconds < 3600:
        m, s = divmod(int(seconds), 60)
        return f"{m}m{s:02d}s"
    h, rem = divmod(int(seconds), 3600)
    m = rem // 60
    return f"{h}h{m:02d}m"


def _output_machine_readable(results: list[_Result], do_null: bool) -> None:
    import json as _json
    if do_null:
        for r in results:
            sys.stdout.write(r.basename + "\x00")
    else:
        data = [
            {
                "basename": r.basename,
                "project_dir": str(r.project_dir),
                "context_lines": r.context_lines,
                "scope": r.scope,
            }
            for r in results
        ]
        print(_json.dumps(data))


def _truncate_line(line: str, term_width: int | None = None) -> str:
    if term_width is None:
        term_width = shutil.get_terminal_size((80, 20)).columns
    cap = max(20, term_width - 1)
    if len(line) <= cap:
        return line
    return line[: cap - 3] + "..."


class _Progress:
    """TTY-aware single-line progress writer with auto-clear."""

    def __init__(self, enabled: bool, stream=None):
        self.enabled = enabled
        self.stream = stream if stream is not None else sys.stderr
        self._width = 0

    def update(self, line: str) -> None:
        if not self.enabled:
            return
        line = _truncate_line(line)
        padding = " " * max(0, self._width - len(line))
        self.stream.write("\r" + line + padding)
        self.stream.flush()
        self._width = max(self._width, len(line))

    def clear(self) -> None:
        if not self.enabled or self._width == 0:
            return
        self.stream.write("\r" + " " * self._width + "\r")
        self.stream.flush()
        self._width = 0


_PICKER_MAX = 10


def _maybe_pick_and_resume(results: list[_Result], do_global: bool) -> int | None:
    """If <=10 results and stdin is a TTY, show picker and exec into ccr.

    Returns exit code, or None if picker was not shown (>10 results or not a TTY).
    """
    if len(results) > _PICKER_MAX or not sys.stdin.isatty():
        return None
    from cc_session_tools.lib.picker import pick_from_list
    labels = [
        f"{r.basename} ({_display_path(r.project_dir)})" if do_global else r.basename
        for r in results
    ]
    idx = pick_from_list(labels)
    if idx is None:
        return 0
    os.execvp("ccr", ["ccr", results[idx].basename])
    return 0  # unreachable; satisfies type checker


def _print_results(
    results: list[_Result],
    do_global: bool,
    *,
    multi_scope: bool = False,
    order_by: str | None = None,
) -> None:
    """Print results to stdout.

    When multi_scope is True, each context line is prefixed with the scope
    tag (e.g. "[name]", "[contents]", "[messages]") so the user can tell
    which scope produced each hit.

    When order_by='update', the update datetime is appended to each result
    header line inside the parenthetical (alongside the project path when
    --global is active).

    A blank line is printed between successive results only when at least one
    of them carries context lines, so pure name-search results (no context)
    remain compact (one line per result).
    """
    prev_had_context = False
    for i, r in enumerate(results):
        has_context = bool(r.context_lines)
        if i > 0 and (prev_had_context or has_context):
            print()
        prev_had_context = has_context
        display_name = _maybe_link(r.basename, r.project_dir / "cc-sessions" / r.basename)
        scope_prefix = f"[{r.scope}] " if multi_scope else ""

        # Build the parenthetical annotation.
        parts: list[str] = []
        if order_by == "update":
            parts.append(_format_update_dt(r.update_mtime))
        elif order_by == "opened":
            parts.append(_format_sentinel_dt(r.opened_mtime, "opened"))
        elif order_by == "active":
            parts.append(_format_sentinel_dt(r.active_mtime, "active"))
        if do_global:
            parts.append(_display_path(r.project_dir))

        if parts:
            annotation = ", ".join(parts)
            print(f"{scope_prefix}{display_name} ({annotation})")
        else:
            print(f"{scope_prefix}{display_name}")

        for line in r.context_lines:
            if multi_scope:
                print(f"  [{r.scope}] {line}")
            else:
                print(f"  {line}")


def _compute_eta(elapsed: float, completed: int, total: int) -> float:
    """Total estimated time: X + (X/Y)*(Z-Y). Returns inf if completed is 0."""
    if completed <= 0:
        return float("inf")
    return elapsed + (elapsed / completed) * (total - completed)


def _batch_sizes(total: int) -> list[int]:
    """Return batch sizes for the three-phase rg strategy.

    <= 10: one batch; <= 110: two batches (10 + rest); > 110: three batches (10 + 100 + rest).
    """
    if total <= 0:
        return []
    if total <= 10:
        return [total]
    if total <= 110:
        return [10, total - 10]
    return [10, 100, total - 110]


def _rg_cmd(query: str, max_bytes: int, targets: list[str]) -> list[str]:
    return [
        "rg", "--no-heading", "-n", "-H", "-F",
        "--color=never", "-C", "1",
        f"--max-filesize={max_bytes}",
        "--", query, *targets,
    ]


def _name_search(
    sessions: list[tuple[Path, Path]], query: str, do_global: bool,
    sort: str = "datetime",
    *,
    do_json: bool = False,
    do_null: bool = False,
    scope_tag: str = "name",
    multi_scope: bool = False,
) -> list[_Result]:
    """Search session basenames. Returns list of matching _Result objects."""
    results: list[_Result] = []
    for sess, proj in sessions:
        if query in sess.name:
            date_key = session_start_date(sess.name)
            assert date_key is not None
            results.append(_Result(date_key, sess.name, proj, [], scope=scope_tag))
    return results


def _build_contents_targets(
    sessions: list[tuple[Path, Path]],
    *,
    include_working: bool,
    include_transcripts: bool,
) -> tuple[dict[str, tuple[Path, Path]], list[str]]:
    """Build (sess_by_dir, target_paths) for rg/grep invocation.

    include_working: include cc-sessions/<basename>/ dirs
    include_transcripts: include ~/.claude/projects/<encoded>/ dirs
    """
    sess_by_dir: dict[str, tuple[Path, Path]] = {}
    target_dirs: list[str] = []

    for sess, proj in sessions:
        if include_working:
            key = str(sess.resolve())
            if key not in sess_by_dir:
                sess_by_dir[key] = (sess, proj)
                target_dirs.append(key)

        if include_transcripts:
            t_dir = transcript_dir_for_project(proj)
            if t_dir.is_dir():
                key = str(t_dir.resolve())
                if key not in sess_by_dir:
                    sess_by_dir[key] = (sess, proj)
                    target_dirs.append(key)

    return sess_by_dir, target_dirs


def _contents_search_with_rg(
    sessions: list[tuple[Path, Path]],
    query: str,
    do_global: bool,
    max_file_size_mb: float,
    *,
    include_working: bool = True,
    include_transcripts: bool = False,
    do_json: bool = False,
    do_null: bool = False,
    scope_tag: str = "contents",
) -> list[_Result]:
    """rg-based search. Returns list of matching _Result objects."""
    n = len(sessions)
    noun = "session" if n == 1 else "sessions"
    max_bytes = int(max_file_size_mb * 1024 * 1024)

    print(
        f"ccs: searching {n} {noun} for '{query}' "
        f"(skipping files > {max_file_size_mb:g} MB)...",
        file=sys.stderr,
    )

    sess_by_dir, _ = _build_contents_targets(
        sessions,
        include_working=include_working,
        include_transcripts=include_transcripts,
    )

    batches = _batch_sizes(n)
    if not batches:
        print(f"ccs: no sessions match '{query}'", file=sys.stderr)
        return []

    all_output_lines: list[str] = []
    total_start = time.monotonic()
    completed = 0

    for batch_idx, batch_size in enumerate(batches):
        batch_sessions = sessions[completed : completed + batch_size]

        batch_targets: list[str] = []
        for sess, proj in batch_sessions:
            if include_working:
                batch_targets.append(str(sess.resolve()))
            if include_transcripts:
                t_dir = transcript_dir_for_project(proj)
                if t_dir.is_dir():
                    batch_targets.append(str(t_dir.resolve()))

        if not batch_targets:
            completed += batch_size
            continue

        cmd = _rg_cmd(query, max_bytes, batch_targets)
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                errors="replace",
                bufsize=1,
            )
        except OSError:
            return _contents_search_with_grep(
                sessions, query, do_global, max_file_size_mb, workers=0,
                include_working=include_working,
                include_transcripts=include_transcripts,
                do_json=do_json, do_null=do_null,
                scope_tag=scope_tag,
            )

        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                all_output_lines.append(line.rstrip("\n"))
            proc.wait()
        except BaseException:
            proc.kill()
            proc.wait()
            raise

        if proc.returncode > 1:
            print("ccs: rg failed; falling back to per-session grep", file=sys.stderr)
            return _contents_search_with_grep(
                sessions, query, do_global, max_file_size_mb, workers=0,
                include_working=include_working,
                include_transcripts=include_transcripts,
                do_json=do_json, do_null=do_null,
                scope_tag=scope_tag,
            )

        completed += batch_size
        total_elapsed = time.monotonic() - total_start

        if batch_idx < len(batches) - 1:  # not the last batch
            eta = _compute_eta(total_elapsed, completed, n)
            eta_str = f"~{_format_duration(eta)}" if eta != float("inf") else "unknown"
            print(
                f"ccs: batch {batch_idx + 1}/{len(batches)} done "
                f"({completed}/{n} sessions, {_format_duration(total_elapsed)} elapsed). "
                f"Est total: {eta_str}",
                file=sys.stderr,
            )

    total_elapsed = time.monotonic() - total_start
    print(
        f"ccs: searched {n} {noun} in {_format_duration(total_elapsed)}",
        file=sys.stderr,
    )

    # Rebuild sess_by_dir with all sessions (not just batched targets) for grouping.
    sess_by_dir, _ = _build_contents_targets(
        sessions,
        include_working=include_working,
        include_transcripts=include_transcripts,
    )

    # Group output lines by session-dir prefix (longest-prefix wins).
    sorted_keys = sorted(sess_by_dir.keys(), key=len, reverse=True)
    grouped: dict[str, list[str]] = {}
    for line in all_output_lines:
        if line == "--":
            continue
        match_key = None
        for k in sorted_keys:
            if line.startswith(k + "/"):
                match_key = k
                break
        if match_key is None:
            continue
        rel = line[len(match_key) + 1:]
        grouped.setdefault(match_key, []).append(rel)

    if not grouped:
        return []

    results: list[_Result] = []
    for k, lines in grouped.items():
        sess, proj = sess_by_dir[k]
        date_key = session_start_date(sess.name)
        assert date_key is not None
        results.append(_Result(date_key, sess.name, proj, lines, scope=scope_tag))

    # Deduplicate: merge context lines for the same session basename.
    seen: dict[str, _Result] = {}
    for r in results:
        if r.basename not in seen:
            seen[r.basename] = r
        else:
            seen[r.basename].context_lines.extend(r.context_lines)
    return list(seen.values())


def _contents_search_with_grep(
    sessions: list[tuple[Path, Path]],
    query: str,
    do_global: bool,
    max_file_size_mb: float,
    workers: int,
    *,
    include_working: bool = True,
    include_transcripts: bool = False,
    do_json: bool = False,
    do_null: bool = False,
    scope_tag: str = "contents",
) -> list[_Result]:
    """Fallback grep path. Returns list of matching _Result objects."""
    n = len(sessions)
    noun = "session" if n == 1 else "sessions"
    max_bytes = int(max_file_size_mb * 1024 * 1024)
    show_progress = sys.stderr.isatty()

    print(
        f"ccs: indexing files in {n} {noun} "
        f"(install ripgrep for ~3x speedup)...",
        file=sys.stderr,
    )

    indexed: list[tuple[Path, Path, list[Path], int]] = []
    total_files = 0
    total_bytes = 0
    total_skipped = 0
    progress = _Progress(show_progress)
    for i, (sess, proj) in enumerate(sessions, start=1):
        files: list[Path] = []
        bytes_: int = 0
        skipped: int = 0

        if include_working:
            w_files, w_bytes, w_skipped = enumerate_session_files(sess, max_bytes=max_bytes)
            files = files + w_files
            bytes_ = bytes_ + w_bytes
            skipped = skipped + w_skipped

        if include_transcripts:
            t_dir = transcript_dir_for_project(proj)
            if t_dir.is_dir():
                t_files, t_bytes, t_skipped = enumerate_session_files(t_dir, max_bytes=max_bytes)
                files = files + t_files
                bytes_ = bytes_ + t_bytes
                skipped = skipped + t_skipped

        indexed.append((sess, proj, files, bytes_))
        total_files += len(files)
        total_bytes += bytes_
        total_skipped += skipped
        progress.update(
            f"indexing [{i}/{n}] {total_files} files, {_format_size(total_bytes)} so far"
        )
    progress.clear()

    skipped_msg = (
        f" (skipped {total_skipped} files > {max_file_size_mb:g} MB)"
        if total_skipped else ""
    )
    print(
        f"ccs: indexed {total_files} files ({_format_size(total_bytes)}) "
        f"across {n} {noun}{skipped_msg}",
        file=sys.stderr,
    )
    if total_files == 0:
        return []

    if workers <= 0:
        workers = os.cpu_count() or 4
    workers = max(1, min(workers, n or 1))
    print(
        f"ccs: searching with {workers} parallel "
        f"{'worker' if workers == 1 else 'workers'}...",
        file=sys.stderr,
    )

    start = time.monotonic()
    results: list[_Result] = []
    completed = 0
    completed_files = 0
    completed_bytes = 0
    progress = _Progress(show_progress)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(grep_files, files, query, 1, sess): (sess, proj, files, bytes_)
            for sess, proj, files, bytes_ in indexed
        }
        for future in as_completed(futures):
            sess, proj, files, bytes_ = futures[future]
            try:
                ctx = future.result()
            except Exception:  # noqa: BLE001
                ctx = []
            if ctx:
                date_key = session_start_date(sess.name)
                assert date_key is not None
                results.append(_Result(date_key, sess.name, proj, ctx, scope=scope_tag))
            completed += 1
            completed_files += len(files)
            completed_bytes += bytes_
            elapsed = time.monotonic() - start
            total_est = _compute_eta(elapsed, completed, n)
            total_est_str = f"~{_format_duration(total_est)}" if total_est != float("inf") else "?"
            pct = int(100 * completed / n)
            progress.update(
                f"searching [{completed}/{n}] ({pct}%)  "
                f"{completed_files}/{total_files} files, "
                f"{_format_size(completed_bytes)}  "
                f"elapsed {_format_duration(elapsed)}  "
                f"est total {total_est_str}"
            )
    progress.clear()
    elapsed = time.monotonic() - start

    print(
        f"ccs: searched {total_files} files ({_format_size(total_bytes)}) "
        f"across {n} {noun} in {_format_duration(elapsed)}",
        file=sys.stderr,
    )

    return results


def _do_contents_search(
    sessions: list[tuple[Path, Path]],
    query: str,
    do_global: bool,
    max_file_size_mb: float,
    workers: int,
    *,
    include_working: bool = True,
    include_transcripts: bool = False,
    do_json: bool = False,
    do_null: bool = False,
    scope_tag: str = "contents",
) -> list[_Result]:
    """Dispatcher: use rg if available, else fall back to grep."""
    if shutil.which("rg"):
        return _contents_search_with_rg(
            sessions, query, do_global, max_file_size_mb,
            include_working=include_working,
            include_transcripts=include_transcripts,
            do_json=do_json, do_null=do_null,
            scope_tag=scope_tag,
        )
    return _contents_search_with_grep(
        sessions, query, do_global, max_file_size_mb, workers,
        include_working=include_working,
        include_transcripts=include_transcripts,
        do_json=do_json, do_null=do_null,
        scope_tag=scope_tag,
    )


def _merge_results(results_by_scope: list[list[_Result]]) -> list[_Result]:
    """Merge results from multiple scopes by session basename.

    Sessions that appear in multiple scopes get multiple _Result entries
    (one per scope) so the scope tag and context lines remain distinct.
    """
    merged: list[_Result] = []
    for scope_results in results_by_scope:
        merged.extend(scope_results)
    return merged


def _print_session_count_footer(
    sessions: list[tuple[Path, Path]],
    *,
    n_empty_before_filter: int,
    n_hook_before_filter: int,
    emptiness_filter: str,
    exclude_hooks: bool,
    scope_label: str,
    machine_readable: bool,
) -> None:
    """Print the 'ccs: searching N sessions (X empty, Y hook) in <scope>' line.

    Suppressed entirely when machine_readable is True (--json / --null).
    """
    if machine_readable:
        return
    n = len(sessions)
    noun = "session" if n == 1 else "sessions"
    parts = []
    if emptiness_filter == "any":
        parts.append(f"{n_empty_before_filter} empty")
    if not exclude_hooks:
        parts.append(f"{n_hook_before_filter} hook")
    inner = ", ".join(parts)
    if inner:
        print(f"ccs: searching {n} {noun} ({inner}) in {scope_label}", file=sys.stderr)
    else:
        print(f"ccs: searching {n} {noun} in {scope_label}", file=sys.stderr)


def _apply_ccl_defaults(args: argparse.Namespace) -> None:
    """The order and limit of ``ccl``, for a listing that gives none."""
    # Set only by the ccl shell function. Applied here, not in the shell, so that
    # argparse prefixes (--lim), --sort and search mode are all seen correctly.
    if os.environ.get("CCS_CCL_DEFAULTS") != "1":
        return
    if args.order_by is None and args.sort is None:
        args.order_by = "active"
        print("ccl: --order-by not given, defaulting to --order-by active", file=sys.stderr)
    if args.limit is None:
        args.limit = 10
        print(
            "ccl: --limit not given, defaulting to --limit 10 (use --limit N to change)",
            file=sys.stderr,
        )


def _print_records(rows: list[dict[str, object]], fields: list[str], fmt: str) -> None:
    if fmt == "json":
        import json as _json

        print(_json.dumps(rows, indent=2))
        return
    import csv

    writer = csv.DictWriter(sys.stdout, fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: " ".join(v) if isinstance(v, list) else v for k, v in row.items()})


def _keep_by_emptiness(session: str, project_dir: Path, emptiness: str) -> bool:
    if emptiness == "any":
        return True
    # None (no transcript found) counts as not empty.
    return (session_is_empty_safe(session, project_dir) is True) is (emptiness == "only")


def _print_no_sessions(is_global: bool) -> None:
    if is_global:
        print("ccs: no sessions found in any configured root", file=sys.stderr)
    else:
        print(
            "ccs: no cc-sessions/ in current directory "
            "(pass --global to search every configured root instead)",
            file=sys.stderr,
        )


def _is_global(args: argparse.Namespace) -> bool:
    return args.do_global or (
        os.environ.get("CCS_DEFAULT_GLOBAL", "").strip() not in ("", "0")
        and not args.local
    )


def _print_found(args: argparse.Namespace, found: list[SessionRecord], is_global: bool) -> int:
    if args.order_by is None and args.sort == "alpha":
        found.sort(key=lambda r: r.basename)
    else:
        newest = {
            "update": lambda r: _get_session_update_mtime(r.project_dir / "cc-sessions" / r.basename),
            "opened": lambda r: r.last_opened,
            "active": lambda r: r.last_active,
        }
        found.sort(key=newest.get(args.order_by, lambda r: r.start_date), reverse=True)

    if args.group_by:
        _print_records(group(found, args.group_by)[: args.limit], group_fields(args.group_by), args.records)
        return 0
    shown = found[: args.limit]
    if args.records:
        _print_records([r.as_dict() for r in shown], list(FIELDS), args.records)
        return 0

    results = [
        _Result(
            r.start_date, r.basename, r.project_dir, [], scope="where",
            opened_mtime=r.last_opened, active_mtime=r.last_active,
        )
        for r in shown
    ]
    if args.json or args.null:
        _output_machine_readable(results, args.null)
        return 0
    if not results:
        print("ccs: no sessions match", file=sys.stderr)
        return 1
    if args.order_by == "update":
        for result in results:
            result.update_mtime = _get_session_update_mtime(result.project_dir / "cc-sessions" / result.basename)
    picked = _maybe_pick_and_resume(results, is_global)
    if picked is not None:
        return picked
    _print_results(results, is_global, order_by=args.order_by)
    return 0


def _query_mode(args: argparse.Namespace) -> int:
    """``--where`` and ``--records``."""
    problem = None
    if any(v is not None for v in (args.query, args.name, args.contents, args.messages)):
        problem = "--where and --records do not take a query, --name, --contents or --messages; use --where terms"
    elif args.group_by and not args.records:
        problem = "--group-by needs --records json or --records csv"
    elif args.group_by and (args.order_by or args.sort):
        problem = "--group-by has its own order, most sessions first; drop --order-by and --sort"
    elif args.limit is not None and args.limit < 1:
        problem = f"--limit must be a positive integer, got {args.limit}"
    if problem:
        print(f"ccs: {problem}", file=sys.stderr)
        return 2
    try:
        query = session_query.parse(args.where) if args.where is not None else None
    except session_query.QueryError as exc:
        print(f"ccs: --where: {exc}", file=sys.stderr)
        return 2
    dates = _parse_date_filter(args)
    if dates is None:
        return 1
    since, before = dates
    if query is None and not args.group_by:
        _apply_ccl_defaults(args)

    is_global = _is_global(args)
    by_folder: dict[tuple[Path, str], list[sessions_db.SessionRow]] = defaultdict(list)
    for row in _collect_session_rows(is_global):
        by_folder[row.project_dir, row.basename].append(row)
    if not by_folder:
        _print_no_sessions(is_global)
        return 1

    progress = _Progress(sys.stderr.isatty())
    found = []
    for i, ((project_dir, name), rows) in enumerate(by_folder.items(), start=1):
        progress.update(f"ccs: checking session {i} of {len(by_folder)}")
        start = rows[0].start_date
        if (since is not None and start < since) or (before is not None and start >= before):
            continue
        if args.exclude_hooks and _is_hook_session(name):
            continue
        record = SessionRecord(rows, max_file_bytes=int(args.max_file_size * 1024 * 1024))
        if (query is None or query.matches(record)) and _keep_by_emptiness(name, project_dir, args.emptiness):
            found.append(record)
    progress.clear()

    if not found and args.where and (words := session_query.lower_case_operators(args.where)):
        print(f"ccs: {', '.join(words)} searched for as a name; operators are in capitals", file=sys.stderr)
    return _print_found(args, found, is_global)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.debug:
        os.environ["CCX_DEBUG"] = "1"
    from cc_session_tools.lib.debug import debug

    if args.where is not None or args.records or args.group_by:
        return _query_mode(args)

    # Resolve scope flags and queries.
    scope_queries = _resolve_scope_queries(args)
    if scope_queries is None:
        return 1

    is_list_mode = _LIST_MODE in scope_queries
    multi_scope = not is_list_mode and len(scope_queries) > 1
    machine_readable = args.json or args.null

    if is_list_mode:
        _apply_ccl_defaults(args)
    args.sort = args.sort or "datetime"

    order_by: str | None = args.order_by
    if args.limit is not None and not is_list_mode and order_by not in ("opened", "active"):
        print(
            "ccs: --limit in a search requires --order-by opened or --order-by active "
            "(search results are not database-indexed — see design decision D1)",
            file=sys.stderr,
        )
        return 2
    if args.limit is not None and args.limit < 1:
        print(
            f"ccs: --limit must be a positive integer, got {args.limit} "
            "(SQLite treats a negative LIMIT as unbounded, and Python's "
            "list[:N] slicing would silently drop from the wrong end)",
            file=sys.stderr,
        )
        return 2

    # Validate date filter args eagerly so bad values are caught before any I/O.
    date_filter: tuple[str | None, str | None] | None = None
    if args.since or args.before or args.days is not None:
        date_filter = _parse_date_filter(args)
        if date_filter is None:
            return 1

    effective_global = _is_global(args)
    scope_label = "global" if effective_global else "cwd"

    debug(f"scope: {'global' if effective_global else f'cwd={Path.cwd()}'}")
    session_rows = _collect_session_rows(
        effective_global,
        order_by=order_by if order_by in ("opened", "active") else None,
        limit=args.limit,
    )
    if not session_rows:
        _print_no_sessions(effective_global)
        return 1
    debug(f"sessions found: {len(session_rows)}")

    # basename -> [SessionRow, ...] (>1 entry means a Ctrl-L fork - two or more live
    # sessions sharing this tag), for O(1) opened/active lookups with zero filesystem
    # stat calls (replaces the old per-session _get_sentinel_mtime). Built BEFORE the
    # (session_dir, project_dir) work list below, and that list is derived from this
    # dict's unique basenames rather than from session_rows directly - session_rows has
    # one row per fork, and building the work list straight from it would duplicate an
    # entry per fork, double-scanning content search and --order-by update's rglob walk
    # for every forked basename (design.md Decision 12 in
    # openspec/changes/release-3-0-0/ - caught by this exact double-count in
    # test_forked_basename_content_search_does_not_double_count). Two forks share one
    # cc-sessions/<basename>/ directory, so scanning it once is correct and sufficient;
    # only the *display* (list-mode rendering below) expands per fork.
    rows_by_basename: dict[str, list[sessions_db.SessionRow]] = defaultdict(list)
    for row in session_rows:
        rows_by_basename[row.basename].append(row)

    # (session_dir, project_dir) pairs — kept for every downstream code path in this
    # file that still needs real filesystem access (emptiness/contents/messages search,
    # --order-by update's rglob walk; see design decision D1). One entry per unique
    # basename, in the order each first appeared in session_rows (preserves SQL-level
    # ordering from _collect_session_rows when --limit was used).
    sessions: list[tuple[Path, Path]] = [
        (rows[0].project_dir / "cc-sessions" / basename, rows[0].project_dir)
        for basename, rows in rows_by_basename.items()
    ]

    # Count hooks and empty sessions BEFORE applying those filters (for the footer).
    n_hook_before_filter = sum(1 for s, _ in sessions if _is_hook_session(s.name))

    if args.exclude_hooks:
        before = len(sessions)
        sessions = [(s, p) for s, p in sessions if not _is_hook_session(s.name)]
        excluded = before - len(sessions)
        if excluded and not machine_readable:
            noun = "session" if excluded == 1 else "sessions"
            print(
                f"ccs: excluded {excluded} hook {noun}",
                file=sys.stderr,
            )

    if date_filter is not None:
        since_key, before_key = date_filter
        def _in_date_range(name: str) -> bool:
            start = session_start_date(name)
            if start is None:
                raise RuntimeError(f"session name '{name}' has no start date")
            return (since_key is None or start >= since_key) and (
                before_key is None or start < before_key
            )

        sessions = [(s, p) for s, p in sessions if _in_date_range(s.name)]

    # Count empty sessions BEFORE applying the emptiness filter (for the footer).
    # Use session_is_empty_safe: None (unknown — no JSONL found) is treated as non-empty.
    n_empty_before_filter = sum(
        1 for s, p in sessions
        if session_is_empty_safe(s.name, p) is True
    )

    # Apply emptiness filter (after date/hooks filters, before search).
    emptiness = args.emptiness  # "only", "exclude", or "any"
    if emptiness != "any":
        filtered: list[tuple[Path, Path]] = []
        for s, p in sessions:
            result = session_is_empty_safe(s.name, p)
            if result is None:
                # Unknown (no JSONL) → treated as non-empty (conservative).
                is_empty = False
            else:
                is_empty = result
            if emptiness == "only" and is_empty:
                filtered.append((s, p))
            elif emptiness == "exclude" and not is_empty:
                filtered.append((s, p))
        sessions = filtered

    # Print the session-count footer, or WARNING if N == 0.
    if not machine_readable:
        if not sessions:
            print(f"ccs: WARNING: no sessions to search ({scope_label})", file=sys.stderr)
            return 1
        _print_session_count_footer(
            sessions,
            n_empty_before_filter=n_empty_before_filter,
            n_hook_before_filter=n_hook_before_filter,
            emptiness_filter=emptiness,
            exclude_hooks=args.exclude_hooks,
            scope_label=scope_label,
            machine_readable=False,
        )

    # ------ List mode ------
    if is_list_mode:
        if order_by == "update":
            # Compute update mtime for each session (rglob walk — done once).
            sessions_with_mtime = [
                (s, proj, _get_session_update_mtime(s))
                for s, proj in sessions
            ]
            sessions_sorted_u = sorted(
                sessions_with_mtime, key=lambda t: t[2], reverse=True
            )
            for s, proj, mtime in sessions_sorted_u[: args.limit]:
                display_name = _maybe_link(s.name, s)
                dt_str = _format_update_dt(mtime)
                if effective_global:
                    print(f"{display_name} ({dt_str}, {_display_path(proj)})")
                else:
                    print(f"{display_name} ({dt_str})")
        elif order_by in ("opened", "active"):
            label = order_by  # "opened" or "active"

            def _rows_mtime(row: sessions_db.SessionRow) -> float:
                return row.last_opened if order_by == "opened" else row.last_active

            def _row_mtime(pair: tuple[Path, Path]) -> float:
                # Sort key for a basename as a whole: its most-recently-touched fork,
                # when it has more than one (the filesystem work list stays one entry
                # per basename regardless - see rows_by_basename's own comment).
                s, _proj = pair
                rows = rows_by_basename.get(s.name)
                if not rows:
                    return 0.0
                return max(_rows_mtime(r) for r in rows)

            # When --limit was set, session_rows already arrived pre-sorted and
            # pre-limited from SQL (see _collect_session_rows), so avoid a second
            # pointless sort of an already-ordered short list.
            if args.limit is not None:
                sessions_sorted_sentinel = sessions
            else:
                sessions_sorted_sentinel = sorted(sessions, key=_row_mtime, reverse=True)
            for s, proj in sessions_sorted_sentinel:
                display_name = _maybe_link(s.name, s)
                rows = rows_by_basename.get(s.name) or []
                if len(rows) > 1:
                    # Forked tag: one line per fork, each independently disambiguated
                    # by uuid, timestamp, and its own transcript size.
                    header = f"{display_name} ({_display_path(proj)}) - {len(rows)} forks:" \
                        if effective_global else f"{display_name} - {len(rows)} forks:"
                    print(header)
                    for row in sorted(rows, key=_rows_mtime, reverse=True):
                        print(f"    {_fork_detail_line(row, proj, label=label)}")
                else:
                    mtime = _rows_mtime(rows[0]) if rows else 0.0
                    dt_str = _format_sentinel_dt(mtime, label)
                    if effective_global:
                        print(f"{display_name} ({dt_str}, {_display_path(proj)})")
                    else:
                        print(f"{display_name} ({dt_str})")
        else:
            def _session_sort_key(pair: tuple[Path, Path]) -> str:
                s, _ = pair
                return session_start_date(s.name) or ""

            if order_by == "start" or args.sort != "alpha":
                sessions_sorted = sorted(sessions, key=_session_sort_key, reverse=True)
            else:
                sessions_sorted = sorted(sessions, key=lambda pair: pair[0].name)

            for s, proj in sessions_sorted[: args.limit]:
                display_name = _maybe_link(s.name, s)
                if effective_global:
                    print(f"{display_name} ({_display_path(proj)})")
                else:
                    print(display_name)
        return 0

    # ------ Search modes ------
    # Execute each active scope search and collect results.
    all_results: list[_Result] = []

    for scope, query in scope_queries.items():
        if query is None:
            raise RuntimeError(f"scope '{scope}' reached search mode without a query")
        if scope == "name":
            scope_results = _name_search(
                sessions, query, effective_global,
                sort=args.sort,
                do_json=args.json, do_null=args.null,
                scope_tag="name",
                multi_scope=multi_scope,
            )
            all_results.extend(scope_results)

        elif scope == "contents":
            scope_results = _do_contents_search(
                sessions, query, effective_global,
                args.max_file_size, args.workers,
                include_working=True,
                include_transcripts=False,
                do_json=args.json, do_null=args.null,
                scope_tag="contents",
            )
            all_results.extend(scope_results)

        elif scope == "messages":
            scope_results = _do_contents_search(
                sessions, query, effective_global,
                args.max_file_size, args.workers,
                include_working=False,
                include_transcripts=True,
                do_json=args.json, do_null=args.null,
                scope_tag="messages",
            )
            all_results.extend(scope_results)

    # Populate update_mtime when --order-by update was requested.
    if order_by == "update":
        sess_mtime_cache: dict[str, float] = {}
        for r in all_results:
            key = r.basename
            if key not in sess_mtime_cache:
                sess_dir = r.project_dir / "cc-sessions" / r.basename
                sess_mtime_cache[key] = _get_session_update_mtime(sess_dir)
            r.update_mtime = sess_mtime_cache[key]
    elif order_by == "opened":
        for r in all_results:
            # One search result per basename regardless of fork count (the search list
            # is filesystem-scoped, not display-expanded - see rows_by_basename's own
            # comment); a forked basename sorts by its most-recently-opened fork.
            rows = rows_by_basename.get(r.basename) or []
            r.opened_mtime = max((row.last_opened for row in rows), default=0.0)
    elif order_by == "active":
        for r in all_results:
            rows = rows_by_basename.get(r.basename) or []
            r.active_mtime = max((row.last_active for row in rows), default=0.0)

    # Sort the combined results.
    all_results = _sort_results(all_results, args.sort, order_by=order_by)

    if machine_readable:
        _output_machine_readable(all_results, args.null)
        return 0

    if not all_results:
        print(f"ccs: no sessions match", file=sys.stderr)
        # Only show did-you-mean for pure name searches.
        if not multi_scope and "name" in scope_queries:
            query = scope_queries["name"]
            if query is None:
                raise RuntimeError("name scope reached did-you-mean without a query")
            all_basenames = [s.name for s, _ in sessions]
            suggestions = difflib.get_close_matches(query, all_basenames, n=3, cutoff=0.4)
            if suggestions:
                print(f"ccs: did you mean: {', '.join(suggestions)}?", file=sys.stderr)
        return 1

    pick_rc = _maybe_pick_and_resume(all_results, effective_global)
    if pick_rc is not None:
        return pick_rc

    _print_results(all_results, effective_global, multi_scope=multi_scope, order_by=order_by)
    return 0


if __name__ == "__main__":
    sys.exit(main())
