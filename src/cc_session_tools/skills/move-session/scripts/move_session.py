#!/usr/bin/env python3
"""Move (copy) and/or rename a Claude Code session.

See ~/.claude/skills/move-session/SKILL.md for usage and design notes.

Three operations are supported, selected by which of --dst-cwd / --rename-tag are
given:
  - MOVE: copy cc-sessions/<tag>/ into a different project cwd, copy the jsonl
    transcript to the new project key dir, and rewrite path strings inside it.
  - RENAME: copy cc-sessions/<tag>/ to cc-sessions/<new-tag>/ in the same parent
    project. The jsonl is not copied and its paths are not rewritten - the
    project key is unchanged, and the source cc-sessions dir is preserved by
    the copy so old paths still resolve.
  - MOVE+RENAME: both at once.

Path-string rewrites in the destination jsonl (MOVE / MOVE+RENAME only - RENAME
does not rewrite paths):
  - long path:     <src-cwd-abs>             -> <dst-cwd-abs>
  - encoded key:   <src-cwd-encoded>         -> <dst-cwd-encoded>
  - tilde form:    ~/<src-rel-to-home>       -> ~/<dst-rel-to-home>   (only if src-cwd-abs is under $HOME)
  - tag substring: cc-sessions/<old-tag>     -> cc-sessions/<new-tag> (MOVE+RENAME only)

Picker label (RENAME / MOVE+RENAME): after any destination verification, the
script appends the custom-title + agent-name pair that /rename writes, carrying
the new tag, to the transcript the session resumes into - the shared jsonl on
RENAME, the destination copy on MOVE+RENAME - so the picker and status line
show the new tag on first resume. A tag-changing operation refuses while any
Claude Code process holds the session, since that process would re-append its
old title after its next prompt.

The script never deletes from the source. In copy mode (default) with tombstoning
on (default):
  - For all operations, writes a TOMBSTONE.md alongside the source cc-sessions/<tag>/.
  - For MOVE / MOVE+RENAME only, ALSO appends a synthetic user/assistant exchange
    to the SOURCE jsonl announcing the move.
  - For RENAME-only, does NOT append jsonl tombstone records: src_jsonl ==
    dst_jsonl in that case (same project key, jsonl never copied), and
    tombstone conversation records would corrupt the transcript the user
    resumes into.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid as uuidlib
from datetime import datetime, timezone
from pathlib import Path

# Shared session-rule validators (single source of truth with ccd).
# Import-* re-exports keep the existing test_validators.py module-attribute
# access (`ms.validate_new_tag`, `ms.matched_session_root`, ...) working without
# changes.
from cc_session_rules import (  # noqa: F401  (re-exported for tests)
    DATE_PREFIX_RE,
    PROJECT_NAME_STRICT_RE,
    PROJ_ROOT_ENV,
    REPO_ROOT_ENV,
    TAG_NEW_RE,
    TAG_SUFFIX_FORMAT_RE,
    check_session_destination,
    check_session_init,
    encode_cwd,
    is_strict_root,
    is_valid_session_cwd,
    load_session_roots,
    matched_session_root,
    proj_root,
    repo_root,
    strict_root_path,
    validate_new_tag,
    validate_strict_project_name,
    validate_strict_tag_suffix,
    validate_tag_suffix_no_spaces,
)
from cc_session_tools.lib import paths
from cc_session_tools.lib.proc_lock import pid_alive

HOOK_SECURITY_PREFIX = "Review this shell command for security risks"
# A transcript written to more recently than this is treated as held by a
# running Claude Code process.
RECENT_WRITE_SECONDS = 30


# ---------- active-session detection ----------

def recent_write_reason(src_jsonl: Path) -> str | None:
    """Return a refusal reason when src_jsonl was modified within the last
    RECENT_WRITE_SECONDS, else None."""
    age = time.time() - src_jsonl.stat().st_mtime
    if age < RECENT_WRITE_SECONDS:
        return f"source jsonl {src_jsonl.name} modified {age:.1f}s ago (CC is actively appending)"
    return None


# Claude Code records a process's start as `procStart`, the output of
# `ps -o lstart=` under LC_ALL=C and TZ=UTC, e.g. "Thu Nov 12 09:24:55 2026".
PROC_START_FORMAT = "%a %b %d %H:%M:%S %Y"
# A live process that started more than this many seconds after its record's
# procStart is a different process that reused the pid.
PID_REUSE_TOLERANCE_SECONDS = 2


def parse_proc_start(text: str) -> int | None:
    """Epoch seconds for a UTC `ps -o lstart=` timestamp, or None if `text`
    is not one."""
    try:
        return calendar.timegm(time.strptime(text.strip(), PROC_START_FORMAT))
    except ValueError:
        return None


def process_start_time(pid: int) -> int | None:
    """Epoch seconds at which the live process `pid` started, read the way
    Claude Code reads it for `procStart`, or None if it cannot be read."""
    try:
        proc = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True, text=True, timeout=1,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return parse_proc_start(proc.stdout)


def pid_reused(record: dict, pid: int) -> bool:
    """True when the live process `pid` started more than
    PID_REUSE_TOLERANCE_SECONDS after the start time `record` recorded. Any
    unknown start time counts as not reused, so uncertainty refuses."""
    recorded = record.get("procStart")
    if not isinstance(recorded, str):
        return False
    recorded_start = parse_proc_start(recorded)
    if recorded_start is None:
        return False
    live_start = process_start_time(pid)
    return live_start is not None and live_start > recorded_start + PID_REUSE_TOLERANCE_SECONDS


def detect_live_holder(session_uuid: str, live_sessions_dir: Path) -> list[str]:
    """Return one refusal reason per live Claude Code process that has the
    session open: a process record <live_sessions_dir>/<pid>.json whose
    sessionId is session_uuid, whose <pid> is alive, and whose pid has not
    been reused by a later process. Independent of whether this script itself
    runs inside Claude Code.

    Used for tag-changing operations: a live process re-appends its in-memory
    title to the transcript after every prompt, which would undo the new
    picker label.
    """
    reasons: list[str] = []
    if live_sessions_dir.is_dir():
        for record in sorted(live_sessions_dir.glob("*.json")):
            if not record.stem.isdigit():
                continue
            try:
                data = json.loads(record.read_text())
            except (OSError, json.JSONDecodeError):
                # Claude Code rewrites these records in place; a half-written
                # one is skipped rather than guessed at.
                continue
            if not (isinstance(data, dict) and data.get("sessionId") == session_uuid):
                continue
            pid = int(record.stem)
            if pid_alive(pid) and not pid_reused(data, pid):
                reasons.append(
                    f"live Claude Code process (pid {pid}) has this session open "
                    f"(process record {record}); if no Claude Code session is open, "
                    f"the record is stale and may be deleted"
                )
    return reasons


def detect_active_source_session(
    src_cwd_abs: str,
    src_jsonl: Path | None,
    src_key_dir: Path,
) -> tuple[bool, list[str]]:
    """Return (is_active, reasons) for whether the *specific* source session
    being moved is the currently running CC session (i.e. we are being invoked
    from inside it).

    Triggers refusal if we're running inside CC AND either of:
      (a) the source jsonl was written within the last 30 seconds (CC is actively
          appending), OR
      (b) realpath(getcwd()) == src_cwd_abs AND the source jsonl is the
          most-recently-modified non-hook-security jsonl in src_key_dir
          (we're in the source project and the source is the freshest session
          there - by far the most likely interpretation: it IS this session).

    Sibling sessions in the same project key are still moveable from inside an
    unrelated active session: even if (b) fires its cwd check, the most-recent
    jsonl in the key dir will be the *running* one (this session), not the
    sibling source - so the second clause of (b) defuses it.
    """
    reasons: list[str] = []
    in_cc = os.environ.get("CLAUDECODE") == "1" or bool(os.environ.get("CLAUDE_PROJECT_DIR"))
    if in_cc:
        reasons.append("running inside Claude Code (CLAUDECODE / CLAUDE_PROJECT_DIR set)")

    src_jsonl_active = False
    if src_jsonl is not None and src_jsonl.exists():
        recent = recent_write_reason(src_jsonl)
        if recent is not None:
            src_jsonl_active = True
            reasons.append(recent)

    cwd_and_freshest = False
    if in_cc and src_jsonl is not None:
        try:
            cwd_real = str(Path.cwd().resolve())
        except OSError:
            cwd_real = ""
        if cwd_real == src_cwd_abs:
            try:
                jsonls = [p for p in src_key_dir.glob("*.jsonl") if p.is_file()]
                non_hook = [p for p in jsonls if not is_hook_security_check(jsonl_summary(p))]
            except Exception:
                non_hook = []
            if non_hook:
                freshest = max(non_hook, key=lambda p: p.stat().st_mtime)
                if freshest.resolve() == src_jsonl.resolve():
                    cwd_and_freshest = True
                    reasons.append(
                        f"cwd matches src_cwd AND src jsonl {src_jsonl.name} is the "
                        f"most-recently-modified jsonl in {src_key_dir.name} "
                        f"(this is almost certainly the running session)"
                    )

    is_active = in_cc and (src_jsonl_active or cwd_and_freshest)
    return is_active, reasons


def print_in_session_recipe(
    src_session_dir: Path,
    src_cwd_abs: str,
    dst_cwd_abs: str,
    src_tag: str,
    dst_tag: str,
    src_key_dir: Path,
    session_uuid: str | None,
    reasons: list[str],
    include_memory: bool,
    no_tombstone: bool,
    uuid_hint: str | None,
    tag_note: str | None,
) -> None:
    cwd_changed = dst_cwd_abs != src_cwd_abs
    tag_changed = dst_tag != src_tag
    op = []
    if cwd_changed:
        op.append("MOVE")
    if tag_changed:
        op.append("RENAME")
    op_label = "+".join(op) or "NO-OP"

    print("=" * 72)
    print(f"REFUSED ({op_label}): cannot move or rename a session while Claude Code has it open")
    print("=" * 72)
    print()
    print("Detection signals:")
    for r in reasons:
        print(f"  - {r}")
    print()
    print("Why this is impossible:")
    print("  Claude Code's process has its cwd and jsonl path fixed at startup.")
    print("  Moving the session while it is still running would create a frozen")
    print("  snapshot at this moment - any further messages in this conversation")
    print("  would still land in the SOURCE session, not the new location.")
    print("  The destination would silently diverge from the live conversation.")
    print()
    if tag_note:
        print(tag_note)
        print()
    print("To do this safely:")
    print()
    print("  # 1. Exit the CC session that has it open  (Ctrl-D, or type /exit)")
    print()
    print("  # 2. From a normal shell, re-run with the same flags:")
    cmd_lines = ["  ccst move-session"]
    cmd_lines.append(f"      --src-session {shlex.quote(str(src_session_dir))}")
    if cwd_changed:
        cmd_lines.append(f"      --dst-cwd     {shlex.quote(dst_cwd_abs)}")
    if tag_changed:
        cmd_lines.append(f"      --rename-tag  {shlex.quote(dst_tag)}")
    if uuid_hint:
        cmd_lines.append(f"      --uuid        {uuid_hint}")
    if include_memory:
        cmd_lines.append(f"      --include-memory")
    if no_tombstone:
        cmd_lines.append(f"      --no-tombstone")
    cmd_lines.append(f"      --execute")
    print(" \\\n".join(cmd_lines))
    print()
    if session_uuid:
        print("  # 3. Resume from the new location:")
        print(f"  cd {shlex.quote(dst_cwd_abs)} && claude --resume {session_uuid}")
        print()
    print("  # 4. (Optional, only after you have verified the destination works)")
    print(f"  rm -rf {shlex.quote(str(src_session_dir))}")
    if cwd_changed and session_uuid:
        # MOVE / MOVE+RENAME: source jsonl is in a different project key dir from
        # the destination, so it can be safely deleted.
        print(f"  rm     {shlex.quote(f'{src_key_dir}/{session_uuid}.jsonl')}")
    elif tag_changed:
        # RENAME-only: project key unchanged, so the jsonl is shared between
        # source and destination. Deleting it would destroy the live transcript.
        print(f"  # (Do NOT delete the jsonl - rename-only kept the same project key,")
        print(f"  #  so the jsonl IS the destination transcript.)")


# ---------- helpers ----------

def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def first_user_text(rec: dict) -> str:
    msg = rec.get("message")
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                return c.get("text", "")
    return ""


def jsonl_summary(path: Path) -> dict:
    """Return summary of a jsonl: first_ts, first_user_text, line_count, cwds, last_uuid, custom_titles."""
    first_ts = None
    first_user = None
    cwds = set()
    n = 0
    last_uuid = None
    last_record = None
    custom_titles: set[str] = set()
    with path.open() as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            n += 1
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not first_ts and d.get("timestamp"):
                first_ts = d["timestamp"]
            if d.get("cwd"):
                cwds.add(d["cwd"])
            if first_user is None and d.get("type") == "user":
                first_user = first_user_text(d)
            if d.get("uuid"):
                last_uuid = d["uuid"]
                last_record = d
            if d.get("type") == "custom-title":
                # Title can live under several keys depending on CC version.
                for k in ("title", "customTitle", "content", "value"):
                    v = d.get(k)
                    if isinstance(v, str) and v:
                        custom_titles.add(v)
    return {
        "path": path,
        "first_ts": first_ts,
        "first_user": first_user or "",
        "lines": n,
        "cwds": cwds,
        "last_uuid": last_uuid,
        "last_record": last_record,
        "custom_titles": custom_titles,
    }


def is_hook_security_check(summary: dict) -> bool:
    return summary["first_user"].startswith(HOOK_SECURITY_PREFIX)


def list_candidate_jsonls(src_key_dir: Path) -> list[dict]:
    """All non-hook-security-check jsonls in the src project key dir, with summaries."""
    out: list[dict] = []
    if not src_key_dir.is_dir():
        return out
    for p in sorted(src_key_dir.glob("*.jsonl")):
        try:
            s = jsonl_summary(p)
        except Exception as e:
            print(f"  warn: could not summarise {p.name}: {e}", file=sys.stderr)
            continue
        if is_hook_security_check(s):
            continue
        out.append(s)
    return out


TAG_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})-")


def discover_session_jsonl(src_key_dir: Path, src_session_dir: Path, uuid_hint: str | None) -> dict:
    """Return the single jsonl matching the source cc-sessions/<tag>/ dir.

    Resolution order:
      1. --uuid hint (exact match wins, even if it's a hook-security-check transcript).
      2. Single non-hook candidate -> use it.
      3. Custom-title match: a custom-title record in the jsonl matches the cc-sessions
         tag (written by `claude -n <tag>` at startup, by /rename, or by this
         script's RENAME).
      4. sessions.db tag match: a RENAME records the new tag suffix in the
         session_tags table, keyed by uuid; a candidate whose recorded suffix
         matches the tag's suffix wins.
      5. Date-prefix fallback: filter by YYYYMMDD prefix vs jsonl first timestamp.
      6. If still ambiguous, list candidates and require --uuid.
    """
    candidates = list_candidate_jsonls(src_key_dir)
    if uuid_hint:
        for c in candidates:
            if c["path"].stem == uuid_hint:
                return c
        target = src_key_dir / f"{uuid_hint}.jsonl"
        if target.exists():
            return jsonl_summary(target)
        raise SystemExit(f"--uuid {uuid_hint} not found under {src_key_dir}")
    if not candidates:
        raise SystemExit(
            f"No non-hook-security-check jsonls found under {src_key_dir}. "
            f"Supply --uuid <id> if you know it."
        )
    if len(candidates) == 1:
        return candidates[0]
    # Step 3: strongest discriminator — a custom-title record matching the cc-sessions
    # tag (set by `claude -n <tag>` at startup, by /rename, or by a RENAME here).
    tag = src_session_dir.name
    by_title = [c for c in candidates if tag in c.get("custom_titles", set())]
    if len(by_title) == 1:
        return by_title[0]
    if by_title:
        candidates = by_title  # narrow before next discriminator
    # Step 4: sessions.db tag lookup. A RENAME records the new tag suffix in
    # sessions.db (session_tags table), keyed by uuid. It resolves a renamed
    # session whose transcript carries no title for the current tag, such as
    # one renamed by an earlier version of this script, which wrote no title.
    from cc_session_tools.lib import sessions_db

    dm = DATE_PREFIX_RE.match(tag)
    tag_suffix = dm.group(2) if dm else tag
    tag_map = sessions_db.lookup_tags([c["path"].stem for c in candidates])
    by_tag_file: list[dict] = [
        c for c in candidates if tag_map.get(c["path"].stem) == tag_suffix
    ]
    if len(by_tag_file) == 1:
        return by_tag_file[0]
    if by_tag_file:
        candidates = by_tag_file  # narrow before date-prefix step
    # Step 5: date-prefix fallback — tag date vs jsonl first_ts.
    m = TAG_DATE_RE.match(src_session_dir.name)
    if m:
        iso_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        on_date = [c for c in candidates if c["first_ts"] and c["first_ts"].startswith(iso_date)]
        if len(on_date) == 1:
            return on_date[0]
        if on_date:
            candidates = on_date
    listing = "\n".join(
        f"  {c['path'].stem}  first_ts={c['first_ts']}  "
        f"titles={sorted(c.get('custom_titles', set()))}  "
        f"first_user={c['first_user'][:50]!r}"
        for c in candidates
    )
    raise SystemExit(
        f"Multiple jsonl candidates for {src_session_dir.name}:\n{listing}\n"
        f"Re-run with --uuid <id> to pick one."
    )


# ---------- copy + rewrite ----------

def apply_replacements(text: str, replacements: list[tuple[str, str]]) -> str:
    """Apply the path-string replacements to `text`, in order. The copy's
    rewrite and verification's expected cwd set both go through this, so the
    two cannot drift apart."""
    for old, new in replacements:
        text = text.replace(old, new)
    return text


def rewrite_jsonl_paths(dst_jsonl: Path, replacements: list[tuple[str, str]]) -> dict:
    """In-place string replace on a jsonl. Returns counts per pattern."""
    counts: dict[str, int] = {}
    text = dst_jsonl.read_text()
    for old, new in replacements:
        counts[old] = text.count(old)
        text = text.replace(old, new)
    dst_jsonl.write_text(text)
    return counts


TOMBSTONE_PREFIX = "[TOMBSTONE]"
TOMBSTONE_MODEL = "tombstone"


def _tombstone_destination_marker(dst_session_dir: Path) -> str:
    """The line in a tombstone notice that names its destination."""
    return f"cc-sessions: {dst_session_dir}\n"


def _is_tombstone_user(rec: dict) -> bool:
    message = rec.get("message")
    return (
        rec.get("type") == "user"
        and isinstance(message, dict)
        and isinstance(message.get("content"), str)
        and message["content"].startswith(TOMBSTONE_PREFIX)
    )


def _is_tombstone_assistant(rec: dict) -> bool:
    message = rec.get("message")
    return isinstance(message, dict) and message.get("model") == TOMBSTONE_MODEL


def tombstone_lines_for_destination(src_jsonl: Path, dst_session_dir: Path) -> int:
    """Lines of `src_jsonl` written by `append_tombstone` for `dst_session_dir`
    or after it: from the first tombstone notice naming `dst_session_dir` to
    the end of the file, the lines that belong to a tombstone pair. Earlier
    tombstones were already in the source when the destination was copied,
    and any other line after that point is not explained by a tombstone."""
    marker = _tombstone_destination_marker(dst_session_dir)
    excluded = 0
    found = False
    with src_jsonl.open() as fh:
        for line in fh:
            if TOMBSTONE_PREFIX not in line and TOMBSTONE_MODEL not in line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            if not found:
                found = _is_tombstone_user(rec) and marker in rec["message"]["content"]
            if found and (_is_tombstone_user(rec) or _is_tombstone_assistant(rec)):
                excluded += 1
    return excluded


def is_own_cwd(cwd: str, src_cwd_abs: str, src_key: str) -> bool:
    """Whether a source `cwd` belongs to the session being moved: the source
    cwd or a path under it, or a path at or under its transcript directory
    (a path with the source project key as a whole component)."""
    return (
        cwd == src_cwd_abs
        or cwd.startswith(src_cwd_abs.rstrip("/") + "/")
        or src_key in Path(cwd).parts
    )


def verify_dst_jsonl(
    src_jsonl: Path,
    dst_jsonl: Path,
    dst_cwd_abs: str,
    src_cwd_abs: str,
    src_key: str,
    *,
    replacements: list[tuple[str, str]],
    strict: bool,
    dst_session_dir: Path,
) -> dict:
    """Run verification checks. Returns dict with results and a bool 'ok'.

    Every cwd in the destination must be dst_cwd_abs, a source cwd the
    rewrite left unchanged, or the rewritten form (`replacements` applied) of
    one of the session's own source cwds (see `is_own_cwd`). A session can
    record cwd values other than its project cwd, such as its own transcript
    directory under ~/.claude/projects/<src-key>, which the key rewrite maps
    to <dst-key>; those are legitimate. The rewrite is a plain string replace,
    so it also turns a sibling such as `<src-cwd>-archive` into a path that
    never existed; that rewritten form is rejected.

    strict=True (post-move, --execute path): require exact line parity and zero
    remaining src-path strings. The destination should be a byte-identical
    rewrite of the source.

    strict=False (--verify-only path): the destination may have grown since the
    move (further messages appended on resume), and the source carries the
    tombstone records appended for `dst_session_dir` after the copy. Those
    tombstone lines are excluded from the source's length; the check then
    enforces that the source is no longer than the destination, every line
    parses as JSON and every cwd is expected. Residual src-path
    strings are reported but do not fail.
    """
    src_lines = sum(1 for _ in src_jsonl.open())
    dst_lines = sum(1 for _ in dst_jsonl.open())
    excluded = 0 if strict else tombstone_lines_for_destination(src_jsonl, dst_session_dir)
    json_ok = json_err = 0
    cwds = set()
    with dst_jsonl.open() as fh:
        for i, line in enumerate(fh, 1):
            line = line.rstrip("\n")
            if not line:
                continue
            try:
                d = json.loads(line)
                json_ok += 1
            except json.JSONDecodeError:
                json_err += 1
                continue
            if d.get("cwd"):
                cwds.add(d["cwd"])
    text = dst_jsonl.read_text()
    remaining_long = text.count(src_cwd_abs)
    remaining_key = text.count(src_key)
    expected_cwds = {dst_cwd_abs}
    for c in jsonl_summary(src_jsonl)["cwds"]:
        rewritten = apply_replacements(c, replacements)
        if rewritten == c or is_own_cwd(c, src_cwd_abs, src_key):
            expected_cwds.add(rewritten)
    cwds_unexpected = sorted(cwds - expected_cwds)
    cwds_clean = not cwds_unexpected
    if strict:
        ok = (
            src_lines == dst_lines
            and json_err == 0
            and remaining_long == 0
            and remaining_key == 0
            and cwds_clean
        )
    else:
        ok = (
            json_err == 0
            and src_lines - excluded <= dst_lines
            and cwds_clean
        )
    return {
        "src_lines": src_lines,
        "dst_lines": dst_lines,
        "src_excluded_lines": excluded,
        "json_ok": json_ok,
        "json_err": json_err,
        "remaining_long": remaining_long,
        "remaining_key": remaining_key,
        "cwds_in_dst": sorted(cwds),
        "cwds_unexpected": cwds_unexpected,
        "strict": strict,
        "ok": ok,
    }


# ---------- tombstone ----------

def make_tombstone_records(last_record: dict | None, src_session_dir: Path, dst_session_dir: Path) -> list[dict]:
    """Build the user/assistant pair to append to the source jsonl.

    Defensive guard: callers should refuse early when last_record is None
    (empty/malformed source jsonl) - main() does this before any copy. This
    guard is a second line of defence in case a future caller forgets.
    """
    if last_record is None:
        raise ValueError(
            "make_tombstone_records: last_record is None (source jsonl had no "
            "parseable records with a uuid). Refuse the operation earlier or "
            "pass --no-tombstone."
        )
    src_cwd = last_record.get("cwd") or ""
    session_id = last_record.get("sessionId")
    version = last_record.get("version", "")
    git_branch = last_record.get("gitBranch", "")
    parent_uuid = last_record.get("uuid")
    user_uuid = str(uuidlib.uuid4())
    asst_uuid = str(uuidlib.uuid4())
    prompt_id = str(uuidlib.uuid4())
    request_id = str(uuidlib.uuid4())
    ts_user = now_iso()
    ts_asst = now_iso()
    notice = (
        f"{TOMBSTONE_PREFIX} This session has been copied to a new working directory by the "
        f"move-session skill on {ts_user}. The live transcript is now at:\n"
        f"  {_tombstone_destination_marker(dst_session_dir)}"
        f"  jsonl:       ~/.claude/projects/{encode_cwd(str(dst_session_dir.parent.parent.resolve()))}/{Path(last_record.get('sessionId', 'session')).name}.jsonl\n"
        f"Continue work in the new location. This source transcript is preserved as a record.\n"
        f"If the destination listed above has itself been moved, follow the chain of "
        f"TOMBSTONE.md files in each successive cc-sessions directory to find the current location."
    )
    user_record = {
        "parentUuid": parent_uuid,
        "isSidechain": False,
        "promptId": prompt_id,
        "type": "user",
        "message": {"role": "user", "content": notice},
        "uuid": user_uuid,
        "timestamp": ts_user,
        "userType": "external",
        "entrypoint": "cli",
        "cwd": src_cwd,
        "sessionId": session_id,
        "version": version,
        "gitBranch": git_branch,
    }
    asst_text = (
        f"Acknowledged. This session has been moved to {dst_session_dir}. "
        f"This transcript is now a tombstone record - resume work from the new location."
    )
    asst_record = {
        "parentUuid": user_uuid,
        "isSidechain": False,
        "message": {
            "model": TOMBSTONE_MODEL,
            "id": f"msg_{asst_uuid}",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": asst_text}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "stop_details": None,
            "usage": {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
            "diagnostics": {},
        },
        "requestId": request_id,
        "type": "assistant",
        "uuid": asst_uuid,
        "timestamp": ts_asst,
        "userType": "external",
        "entrypoint": "cli",
        "cwd": src_cwd,
        "sessionId": session_id,
        "version": version,
        "gitBranch": git_branch,
    }
    return [user_record, asst_record]


def append_tombstone(src_jsonl: Path, last_record: dict, src_session_dir: Path, dst_session_dir: Path) -> int:
    records = make_tombstone_records(last_record, src_session_dir, dst_session_dir)
    with src_jsonl.open("a") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(records)


# ---------- picker label ----------

def picker_label_records(session_uuid: str, tag: str) -> list[dict]:
    """The custom-title + agent-name pair Claude Code's /rename appends. The
    picker and status line take the session's label from these records."""
    return [
        {"type": "custom-title", "customTitle": tag, "sessionId": session_uuid},
        {"type": "agent-name", "agentName": tag, "sessionId": session_uuid},
    ]


def encode_record(record: dict) -> str:
    """One jsonl line in Claude Code's own compact form (no trailing newline)."""
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


# How much of the transcript's end append_picker_label reads back to confirm
# the pair it appended.
PICKER_LABEL_TAIL_BYTES = 64 * 1024


def append_picker_label(jsonl: Path, session_uuid: str, tag: str) -> None:
    """Append the picker-label pair for `tag` to `jsonl` in a single write,
    starting on a fresh line, then re-read the last two lines and confirm they
    parse back to the intended records. Exits 1 naming the transcript if not."""
    records = picker_label_records(session_uuid, tag)
    with jsonl.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        needs_newline = False
        if fh.tell() > 0:
            fh.seek(-1, os.SEEK_END)
            needs_newline = fh.read(1) != b"\n"
    payload = ("\n" if needs_newline else "") + "".join(encode_record(r) + "\n" for r in records)
    with jsonl.open("a", encoding="utf-8") as fh:
        fh.write(payload)

    # Only the tail is read and decoded: the appended pair is far smaller than
    # the window, and earlier history may hold bytes that are not valid UTF-8.
    with jsonl.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        fh.seek(max(0, fh.tell() - PICKER_LABEL_TAIL_BYTES))
        window = fh.read()
    tail = window.splitlines()[-len(records):]
    try:
        written = [json.loads(line.decode("utf-8", errors="replace")) for line in tail]
    except json.JSONDecodeError as e:
        raise SystemExit(f"Picker label append did not parse back ({e}): {jsonl}")
    if written != records:
        raise SystemExit(
            f"Picker label append did not read back as the intended records: {jsonl}"
        )


def sync_sessions_table(
    src_project_dir: Path,
    src_basename: str,
    dst_project_dir: Path,
    dst_basename: str,
    uuid: str,
) -> str:
    """Re-key the sessions.db `sessions` table to mirror a move/rename, for the ONE
    fork whose transcript this invocation actually moved (`uuid`, resolved by
    discover_session_jsonl() to the single jsonl this move operates on - never every
    row sharing (project_dir, basename)). A tag with other live forks has other rows
    for the same basename whose transcripts this move does not touch; re-keying them
    too would point their DB rows at a project_dir their actual transcript file never
    moved to, which is worse than leaving them alone. Uses delete_session_row_exact()
    (not delete_session_row(), which deletes every fork sharing the basename) for
    exactly this reason.

    The sessions table is keyed by (project_dir, basename, uuid) and does NOT follow a
    filesystem move: before the SQLite migration the .last-opened/.last-active
    sentinels lived inside cc-sessions/<tag>/ and moved with the directory for
    free; now they are rows keyed by identity, not location. Without this re-key the
    old row is stale and no row exists for the destination, so ccr/ccs can no longer
    enumerate the moved session.

    Copies the source row's last_opened/last_active and machine onto a fresh destination
    row, then deletes the source row. A pre-migration session (or a fork whose row
    was never written) may have no source row; in that case we still create the
    destination row (so it becomes discoverable going forward) and there is nothing
    to delete.

    Returns a human-readable summary line for the caller to print.
    """
    from cc_session_tools.lib import sessions_db

    src_rows = sessions_db.list_sessions(project_dir=src_project_dir)
    src_row = next(
        (r for r in src_rows if r.basename == src_basename and r.uuid == uuid), None
    )

    sessions_db.ensure_session_row(
        dst_project_dir, dst_basename, uuid=uuid, machine=src_row.machine if src_row else None
    )
    if src_row is None:
        return (
            f"sessions.db: no source row for ({src_project_dir}, {src_basename}, {uuid}) "
            f"(pre-migration session, or a fork with no row yet); created destination row "
            f"({dst_project_dir}, {dst_basename}, {uuid}) for discoverability"
        )
    # Re-apply timestamps to the destination. touch_* upserts; the row already
    # exists from ensure_session_row above, so these are pure updates.
    if src_row.last_opened:
        sessions_db.touch_last_opened(
            dst_project_dir, dst_basename, uuid=uuid, when=src_row.last_opened
        )
    if src_row.last_active:
        sessions_db.touch_last_active(
            dst_project_dir, dst_basename, uuid=uuid, when=src_row.last_active
        )
    sessions_db.delete_session_row_exact(src_project_dir, src_basename, uuid)
    return (
        f"sessions.db: re-keyed row ({src_project_dir}, {src_basename}, {uuid}) -> "
        f"({dst_project_dir}, {dst_basename}, {uuid}) "
        f"[last_opened={src_row.last_opened}, last_active={src_row.last_active}]"
    )


def write_tombstone_md(src_session_dir: Path, dst_session_dir: Path, dst_jsonl: Path) -> Path:
    md = src_session_dir / "TOMBSTONE.md"
    md.write_text(
        f"# Session moved\n\n"
        f"This session was copied to a new project directory on {now_iso()} by the "
        f"`move-session` skill.\n\n"
        f"- New session folder: `{dst_session_dir}`\n"
        f"- New transcript: `{dst_jsonl}`\n\n"
        f"Continue work in the new location. The source files here are preserved "
        f"as a record and can be deleted manually once you have verified the new "
        f"location works.\n\n"
        f"If the destination folder above also contains a TOMBSTONE.md, the session "
        f"has been moved again since this tombstone was written - follow the chain of "
        f"TOMBSTONE.md files to find the current location.\n"
    )
    return md


# ---------- strict-root tag derivation ----------

def derive_strict_tag(src_tag: str, src_project: str, dst_project: str) -> str:
    """The tag a MOVE into strict-root project `dst_project` uses when the
    source tag lacks the `<dst_project>-` prefix: keep the YYYYMMDD- prefix,
    strip one leading `<src_project>-` from the suffix, then prefix
    `<dst_project>-` unless the remainder already starts with it. Purely
    mechanical: `scratch-build-x` into `building` gives `building-build-x`. The
    result still has to pass every destination rule."""
    m = DATE_PREFIX_RE.match(src_tag)
    date, suffix = (m.group(1), m.group(2)) if m else ("", src_tag)
    src_prefix = f"{src_project}-"
    if suffix == src_project:
        rest = ""
    elif suffix.startswith(src_prefix):
        rest = suffix[len(src_prefix):]
    else:
        rest = suffix
    dst_prefix = f"{dst_project}-"
    if rest == dst_project:
        # No label beyond the project name: the result fails validation and
        # the user picks a tag with --rename-tag.
        new_suffix = dst_project
    elif rest.startswith(dst_prefix):
        new_suffix = rest
    elif rest:
        new_suffix = dst_prefix + rest
    else:
        new_suffix = dst_project
    return f"{date}-{new_suffix}" if date else new_suffix


def tag_change_note(old_tag: str, new_tag: str, dst_project: str) -> str:
    return (
        f"NOTE: tag changed from {old_tag} to {new_tag} (destination project "
        f"'{dst_project}' requires tag suffix to start with '{dst_project}-')"
    )


# ---------- main ----------

def main() -> int:
    ap = argparse.ArgumentParser(description="Move and/or rename a Claude Code session")
    ap.add_argument("--src-session", required=True, help="Path to source cc-sessions/<tag>/ directory")
    ap.add_argument("--dst-cwd", help="Path to destination working directory. Optional if --rename-tag is given. Must be a direct subdir of a session root ($CLAUDE_SESSION_TOOLS_REPO_ROOT or $CLAUDE_SESSION_TOOLS_PROJ_ROOT).")
    ap.add_argument("--rename-tag", help="New tag for the cc-sessions directory. Original YYYYMMDD- prefix MUST be preserved. May be combined with --dst-cwd to rename and move at once.")
    ap.add_argument("--uuid", help="Disambiguate when multiple jsonls match")
    ap.add_argument("--include-memory", action="store_true", help="Also copy ~/.claude/projects/<src-key>/memory/")
    ap.add_argument("--no-tombstone", action="store_true", help="Skip the source-side tombstone records and TOMBSTONE.md")
    ap.add_argument("--execute", action="store_true", help="Actually perform the copy. Default is dry-run.")
    ap.add_argument("--verify-only", action="store_true", help="Skip copy/rewrite; only re-run verification (requires --dst-cwd).")
    ap.add_argument("--force", action="store_true",
                    help="Bypass root-membership and strict-root rules on the destination. "
                         "Tag-format checks (no spaces/underscores/double-dashes/trailing dash, "
                         "immutable YYYYMMDD prefix) still apply.")
    ap.add_argument("--no-auto-rename", action="store_true",
                    help="On a MOVE into a strict-root project whose tag lacks the "
                         "'<project>-' prefix, fail instead of deriving a compliant tag.")
    args = ap.parse_args()

    if args.verify_only and not args.dst_cwd:
        raise SystemExit("--verify-only requires --dst-cwd")
    if not args.dst_cwd and not args.rename_tag:
        raise SystemExit("Must supply at least one of --dst-cwd or --rename-tag")

    src_session_dir = Path(args.src_session).expanduser().resolve()
    if not src_session_dir.is_dir():
        raise SystemExit(f"Source session directory not found: {src_session_dir}")
    if src_session_dir.parent.name != "cc-sessions":
        raise SystemExit(
            f"Expected --src-session to point to a cc-sessions/<tag>/ directory; "
            f"got parent {src_session_dir.parent.name!r}"
        )

    src_cwd_abs = str(src_session_dir.parent.parent)
    src_tag = src_session_dir.name

    if args.dst_cwd:
        dst_cwd_path = Path(args.dst_cwd).expanduser().resolve()
        if not dst_cwd_path.is_dir():
            raise SystemExit(f"Destination cwd not found: {dst_cwd_path}")
        dst_cwd_abs = str(dst_cwd_path)
    else:
        dst_cwd_path = Path(src_cwd_abs)
        dst_cwd_abs = src_cwd_abs

    # Resolve dst tag before validation so the strict-root tag-prefix check
    # sees the value that will actually be on disk after the move.
    dst_tag = args.rename_tag if args.rename_tag else src_tag

    # Run all destination rules through the shared validator (single source of
    # truth with ccd). Always-on checks: --rename-tag format + immutable date
    # prefix when renaming. Bypassed by --force: root membership, strict-root
    # project-name and tag-prefix rules.
    ok, errors = check_session_destination(
        dst_cwd_abs=dst_cwd_path,
        dst_tag=dst_tag,
        src_tag=src_tag,
        force=args.force,
    )
    # A MOVE whose only failure is the destination strict-root tag-prefix rule
    # retries with a derived compliant tag and becomes a MOVE+RENAME. That
    # rule's error is only ever produced for a strict-root destination, so it
    # being the sole error is the trigger; any other error fails below with no
    # derivation. The derived tag then meets the clobber check like any other.
    tag_note: str | None = None
    if not ok and not args.rename_tag and not args.no_auto_rename and dst_cwd_abs != src_cwd_abs:
        dst_project = dst_cwd_path.name
        src_suffix_m = DATE_PREFIX_RE.match(src_tag)
        src_suffix = src_suffix_m.group(2) if src_suffix_m else src_tag
        # validate_strict_tag_suffix also reports a suffix that has the prefix
        # but no label; only a missing prefix is something derivation fixes.
        prefix_error = (
            "" if src_suffix.startswith(f"{dst_project}-")
            else validate_strict_tag_suffix(src_suffix, dst_project)
        )
        if prefix_error and errors == [prefix_error]:
            derived = derive_strict_tag(src_tag, Path(src_cwd_abs).name, dst_project)
            derived_ok, derived_errors = check_session_destination(
                dst_cwd_abs=dst_cwd_path,
                dst_tag=derived,
                src_tag=src_tag,
                force=False,
            )
            if derived_ok:
                ok, dst_tag = True, derived
                tag_note = tag_change_note(src_tag, derived, dst_project)
            else:
                errors.append(
                    f"automatic tag derivation produced {derived!r}, which also fails:"
                )
                errors.extend(f"  {e}" for e in derived_errors)
    if not ok:
        msg = "Destination validation failed:\n" + "\n".join(f"  {e}" for e in errors)
        if not args.force:
            msg += "\n  (pass --force to bypass root and strict-root checks; tag-format checks still apply)"
        raise SystemExit(msg)

    # For the plan output below we still need the matched root (when there is
    # one). With --force on a non-root cwd, this is None and we skip the line.
    roots = load_session_roots()
    dst_root = matched_session_root(dst_cwd_path, roots)

    if dst_cwd_abs == src_cwd_abs and dst_tag == src_tag:
        raise SystemExit("Source and destination are identical - nothing to do.")

    src_key = encode_cwd(src_cwd_abs)
    dst_key = encode_cwd(dst_cwd_abs)
    projects_root = paths.claude_projects_dir()
    src_key_dir = projects_root / src_key
    dst_key_dir = projects_root / dst_key
    dst_session_dir = dst_cwd_path / "cc-sessions" / dst_tag

    summary = discover_session_jsonl(src_key_dir, src_session_dir, args.uuid)
    src_jsonl: Path = summary["path"]
    session_uuid = src_jsonl.stem
    dst_jsonl = dst_key_dir / f"{session_uuid}.jsonl"

    tasks_root = paths.claude_tasks_dir()
    src_task_key = encode_cwd(str(src_session_dir))
    dst_task_key = encode_cwd(str(dst_session_dir))
    src_task_dir = tasks_root / src_task_key
    dst_task_dir = tasks_root / dst_task_key
    src_task_json_count = len(list(src_task_dir.glob("*.json"))) if src_task_dir.is_dir() else 0

    # Refuse early on empty/malformed source jsonl when tombstoning is on.
    # The tombstone path needs the last record (parentUuid chain, sessionId,
    # cwd, version, gitBranch). If the source jsonl has no parseable records
    # with a uuid, last_record will be None and we'd crash deep inside
    # make_tombstone_records. Surface the problem before any copy happens.
    if not args.no_tombstone and summary.get("last_record") is None:
        raise SystemExit(
            f"Source jsonl has no parseable records with a uuid: {src_jsonl}\n"
            f"  lines in jsonl: {summary['lines']}\n"
            f"This usually means an empty or malformed transcript.\n"
            f"Either pick a different source, fix the transcript, or pass\n"
            f"--no-tombstone to skip the source-side tombstone step."
        )

    # Refuse if we're being invoked from inside the source CC session itself.
    is_active, reasons = detect_active_source_session(src_cwd_abs, src_jsonl, src_key_dir)
    # A tag-changing operation also refuses, wherever the script runs, while
    # any Claude Code process holds the session: that process re-appends its
    # in-memory title after every prompt, which would revert the picker label
    # written below. Signals: a live process record naming the session, or a
    # transcript written within RECENT_WRITE_SECONDS.
    if dst_tag != src_tag:
        holders = detect_live_holder(session_uuid, paths.claude_live_sessions_dir())
        reasons.extend(holders)
        recent = recent_write_reason(src_jsonl)
        if recent is not None and not any(r.startswith(f"source jsonl {src_jsonl.name} ") for r in reasons):
            reasons.append(recent)
        if holders or recent is not None:
            is_active = True
    if is_active and not args.verify_only:
        print_in_session_recipe(
            src_session_dir=src_session_dir,
            src_cwd_abs=src_cwd_abs,
            dst_cwd_abs=dst_cwd_abs,
            src_tag=src_tag,
            dst_tag=dst_tag,
            src_key_dir=src_key_dir,
            session_uuid=session_uuid,
            reasons=reasons,
            include_memory=args.include_memory,
            no_tombstone=args.no_tombstone,
            uuid_hint=args.uuid,
            tag_note=tag_note,
        )
        return 2

    # What kind of operation is this?
    cwd_changed = (dst_cwd_abs != src_cwd_abs)
    tag_changed = (dst_tag != src_tag)
    op = []
    if cwd_changed:
        op.append("MOVE")
    if tag_changed:
        op.append("RENAME")
    op_label = "+".join(op) or "NO-OP"

    # Build path-string replacements for the destination jsonl.
    # If cwd is not changing, the source jsonl IS the destination jsonl (same
    # project key) and we do NOT rewrite it - source cc-sessions/<old-tag>/ is
    # preserved by copy, so old paths still resolve.
    home = str(Path.home())
    replacements: list[tuple[str, str]] = []
    if cwd_changed:
        replacements.append((src_cwd_abs, dst_cwd_abs))
        # Defense in depth: the encoded project-key form ("-mnt-c-...") doesn't
        # currently appear inside jsonl payloads in any CC version we've seen,
        # but if it ever does (e.g. embedded in a tool-result string referencing
        # the projects dir) we want to catch it. Expect 0 hits in normal runs;
        # a non-zero count is informative, not alarming.
        replacements.append((src_key, dst_key))
        if src_cwd_abs.startswith(home + "/"):
            rel_src = src_cwd_abs[len(home) + 1:]
            rel_dst = dst_cwd_abs[len(home) + 1:] if dst_cwd_abs.startswith(home + "/") else dst_cwd_abs
            replacements.append((f"~/{rel_src}", f"~/{rel_dst}"))
        if tag_changed:
            # Combined move + rename: also rewrite cc-sessions/<old>/ -> cc-sessions/<new>/
            replacements.append((f"cc-sessions/{src_tag}", f"cc-sessions/{dst_tag}"))

    # ----- plan -----
    print("=" * 72)
    print(f"PLAN ({op_label})")
    print("=" * 72)
    if tag_note:
        print(f"  {tag_note}")
    print(f"  src cwd            : {src_cwd_abs}")
    print(f"  dst cwd            : {dst_cwd_abs}{' (same)' if not cwd_changed else ''}")
    if dst_root is not None:
        strict_note = " [strict]" if is_strict_root(dst_root) else ""
        print(f"  dst cwd valid      : yes (under root: {dst_root}{strict_note})")
    else:
        print(f"  dst cwd valid      : --force (cwd not under any configured root)")
    print(f"  src tag            : {src_tag}")
    print(f"  dst tag            : {dst_tag}{' (same)' if not tag_changed else ''}")
    print(f"  src session dir    : {src_session_dir}")
    print(f"  dst session dir    : {dst_session_dir}")
    print(f"  src jsonl          : {src_jsonl}")
    if cwd_changed:
        print(f"  dst jsonl          : {dst_jsonl}")
    else:
        print(f"  dst jsonl          : (same as src - rename does not move the jsonl)")
    print(f"  session uuid       : {session_uuid}")
    print(f"  jsonl lines        : {summary['lines']}")
    print(f"  jsonl first user   : {summary['first_user'][:80]!r}")
    if replacements:
        print(f"  string replacements:")
        for old, new in replacements:
            print(f"    {old!r}\n      -> {new!r}")
    else:
        print(f"  string replacements: none (rename-only, jsonl paths unchanged)")
    if tag_changed:
        print(f"  picker label       : {dst_tag!r} appended to {'dst' if cwd_changed else 'src'} jsonl")
    if src_task_json_count > 0:
        print(f"  src task dir       : {src_task_dir} ({src_task_json_count} .json files)")
        print(f"  dst task dir       : {dst_task_dir}")
    else:
        print(f"  task migration     : none (no task dir at {src_task_dir})")
    print(f"  include memory     : {args.include_memory}")
    print(f"  tombstone          : {not args.no_tombstone}")
    print(f"  mode               : {'EXECUTE' if args.execute else 'DRY-RUN' if not args.verify_only else 'VERIFY-ONLY'}")
    print()

    # Pre-flight clobber checks (skip in verify-only).
    if not args.verify_only:
        clobber_targets = [dst_session_dir]
        if cwd_changed:
            clobber_targets.append(dst_jsonl)
        if src_task_dir.is_dir():
            clobber_targets.append(dst_task_dir)
        for p in clobber_targets:
            if p.exists():
                raise SystemExit(f"ABORT: destination already exists: {p}")

    if args.verify_only:
        if not dst_jsonl.exists():
            raise SystemExit(f"--verify-only: destination jsonl not found: {dst_jsonl}")
        v = verify_dst_jsonl(
            src_jsonl, dst_jsonl, dst_cwd_abs, src_cwd_abs, src_key,
            replacements=replacements, strict=False, dst_session_dir=dst_session_dir,
        )
        print_verify(v)
        return 0 if v["ok"] else 1

    if not args.execute:
        print("Dry-run complete. Pass --execute to perform the operation.")
        return 0

    # ----- execute -----
    print("=" * 72)
    print(f"EXECUTING ({op_label})")
    print("=" * 72)
    if tag_note:
        print(f"  {tag_note}")

    # Paths this run creates before verification, in creation order, so a
    # failed copy or verification can remove exactly these and nothing that
    # existed before. The clobber check above proved the session dir and dst
    # jsonl did not exist; their parents are recorded only when this run
    # makes them.
    created: list[Path] = []
    try:
        if not dst_session_dir.parent.exists():
            created.append(dst_session_dir.parent)
        dst_session_dir.parent.mkdir(parents=True, exist_ok=True)
        created.append(dst_session_dir)
        shutil.copytree(src_session_dir, dst_session_dir)
        print(f"  copied {src_session_dir} -> {dst_session_dir}")

        if cwd_changed:
            if not dst_key_dir.exists():
                created.append(dst_key_dir)
            dst_key_dir.mkdir(parents=True, exist_ok=True)
            created.append(dst_jsonl)
            shutil.copyfile(src_jsonl, dst_jsonl)
            print(f"  copied {src_jsonl} -> {dst_jsonl}")
            counts = rewrite_jsonl_paths(dst_jsonl, replacements)
            for old, new in replacements:
                print(f"  rewrote {counts[old]:>4} occurrences: {old!r} -> {new!r}")
    except BaseException as e:
        # Includes KeyboardInterrupt, so an interrupted copy is not left half
        # written either; only an Exception is reported as a plain failure.
        print()
        print(f"COPY: FAIL - {type(e).__name__}: {e}")
        print("Rolling back what this run created (the source is untouched):")
        if rollback_created(created, dst_session_dir):
            print("Rollback complete. Fix the cause and re-run the same command.")
        if not isinstance(e, Exception):
            raise
        return 1

    if cwd_changed:
        # Verify before anything else is written (memory, tombstone, labels,
        # sessions.db), so a failure has only the copies above to undo.
        print()
        v = verify_dst_jsonl(
            src_jsonl, dst_jsonl, dst_cwd_abs, src_cwd_abs, src_key,
            replacements=replacements, strict=True, dst_session_dir=dst_session_dir,
        )
        print_verify(v)
        if not v["ok"]:
            print()
            print("VERIFY: FAIL - destination jsonl did not pass all checks. NOT writing tombstone.")
            print("Rolling back what this run created (the source is untouched):")
            if rollback_created(created, dst_session_dir):
                print("Rollback complete. Fix the cause and re-run the same command.")
            return 1
        print()
    else:
        print(f"  jsonl NOT copied (rename-only; same project key)")

    # Memory handling (only meaningful when project key changes).
    # Auto-include if the source project key contains exactly one session
    # (the one being moved): the memory effectively belonged to it, and
    # leaving it behind would orphan the memory dir.
    src_mem = src_key_dir / "memory"
    dst_mem = dst_key_dir / "memory"
    sole_session_in_src_key = (
        cwd_changed
        and len(list_candidate_jsonls(src_key_dir)) == 1
    )
    effective_include_memory = args.include_memory or (
        sole_session_in_src_key and src_mem.is_dir() and not dst_mem.exists()
    )
    if not cwd_changed:
        if args.include_memory:
            # User explicitly asked for memory copy but the operation is
            # rename-only - there is no destination project key to copy into,
            # because the project key is unchanged. Warn loudly and continue.
            print(f"  WARNING: --include-memory ignored (rename-only; same project key, same memory).")
        else:
            print(f"  memory N/A (rename-only; same project key, same memory)")
    elif effective_include_memory:
        if src_mem.is_dir():
            if dst_mem.exists():
                print(f"  WARNING: destination memory exists; not overwriting: {dst_mem}")
            else:
                shutil.copytree(src_mem, dst_mem)
                why = "(--include-memory)" if args.include_memory else "(auto: source key had only this session)"
                print(f"  copied memory {why}: {src_mem} -> {dst_mem}")
        else:
            print(f"  no source memory to copy ({src_mem} does not exist)")
    else:
        if src_mem.is_dir():
            print(f"  memory NOT copied (default). Source memory exists at: {src_mem}")
            print(f"  pass --include-memory to copy it.")
        else:
            print(f"  memory NOT copied (default; source memory does not exist anyway).")

    # Picker label: on a tag change, append the custom-title + agent-name pair
    # /rename would write to the transcript the session resumes into (the
    # shared jsonl on RENAME-only, the verified destination copy on
    # MOVE+RENAME), so the picker and status line show the new tag on first
    # resume. Placed after verification, whose line-parity check it would
    # otherwise break, and before the tombstone, so a failed append leaves the
    # source untouched.
    if tag_changed:
        resume_jsonl = dst_jsonl if cwd_changed else src_jsonl
        append_picker_label(resume_jsonl, session_uuid, dst_tag)
        print(f"  set picker label {dst_tag!r} in {resume_jsonl}")

    # Tombstone (always informative when something changed).
    # IMPORTANT: jsonl tombstone records are appended to the SOURCE jsonl only
    # when the project key changes (MOVE / MOVE+RENAME). For RENAME-only the
    # source jsonl IS the destination jsonl (same project key, jsonl never
    # copied) - tombstone records are conversation content claiming the
    # session has moved, and in the transcript the user resumes into they
    # would corrupt the conversation. The TOMBSTONE.md file is still
    # written to the source cc-sessions/ dir in both cases, since that dir is
    # always preserved as a record after the copy.
    if not args.no_tombstone:
        if cwd_changed:
            n = append_tombstone(src_jsonl, summary["last_record"], src_session_dir, dst_session_dir)
            print(f"  appended {n} tombstone records to {src_jsonl}")
        else:
            print(f"  jsonl tombstone records skipped (rename-only; src jsonl is the transcript the session resumes into - tombstone records would corrupt the conversation)")
        md = write_tombstone_md(src_session_dir, dst_session_dir, dst_jsonl)
        print(f"  wrote {md}")
    else:
        print("  tombstone skipped (--no-tombstone)")

    # Task file migration: ~/.claude/tasks/<src-session-key>/ -> ~/.claude/tasks/<dst-session-key>/
    # Applies to all operation types (MOVE, RENAME, MOVE+RENAME) because the session dir path
    # changes in all three cases, making the old task key unreachable.
    if src_task_dir.is_dir():
        shutil.copytree(src_task_dir, dst_task_dir)
        migrated_count = len(list(dst_task_dir.glob("*.json")))
        print(f"  copied task dir ({migrated_count} .json files): {src_task_dir} -> {dst_task_dir}")
    else:
        print(f"  task files: none (no task dir at {src_task_dir} - skipped)")

    # sessions.db re-key: the `sessions` table (used by ccr/ccs to enumerate
    # sessions) is keyed by (project_dir, basename) and does not follow a
    # filesystem move. Re-key it here for ALL operation types (MOVE, RENAME,
    # MOVE+RENAME) so the moved session stays discoverable at its new location.
    sync_summary = sync_sessions_table(
        src_project_dir=Path(src_cwd_abs),
        src_basename=src_tag,
        dst_project_dir=dst_cwd_path,
        dst_basename=dst_tag,
        uuid=summary["path"].stem,
    )
    print(f"  {sync_summary}")

    # Messaging safety: refresh display tags in any pending messages that
    # reference the moved session's uuid, and re-anchor the cursor on a
    # project move. uuid routing is unaffected (messages are never orphaned
    # by a rename), so this is cosmetic + an explicit cursor call site.
    try:
        from cc_session_tools.lib.messaging.move_safety import (
            refresh_display_tags, relocate_cursor,
        )
        if session_uuid:
            refresh_display_tags(uuid=session_uuid, new_tag=dst_tag)
            if cwd_changed:
                relocate_cursor(
                    uuid=session_uuid,
                    old_partition="",  # source partition not needed (uuid-keyed)
                    new_partition="",
                )
    except ImportError:
        pass  # messaging lib not installed; nothing to refresh

    if tag_changed:
        # Record the new tag suffix in sessions.db (session_tags table). This
        # keeps session_tags coherent with the cc-sessions directory, so
        # find_jsonl_for_session(dst_tag) confirms the session through its
        # tag-row strategy and discover_session_jsonl()'s step 4 can tell it
        # apart from same-date siblings in a later move. write_tag upserts, so
        # this overwrites any stale row for this uuid with the new suffix.
        from cc_session_tools.lib import sessions_db

        dst_tag_m = DATE_PREFIX_RE.match(dst_tag)
        dst_tag_suffix = dst_tag_m.group(2) if dst_tag_m else dst_tag
        sessions_db.write_tag(session_uuid, dst_tag_suffix)
        print(f"  recorded tag in sessions.db: {session_uuid} -> {dst_tag_suffix}")

    # Cleanup script generation: the user can't easily delete the source via
    # `rm -rf` because the bash-hard-deny hook blocks local-file deletion. We
    # write a script they can `bash` themselves AFTER they have verified the
    # destination resumes correctly.
    cleanup_script = write_cleanup_script(
        src_session_dir=src_session_dir,
        src_jsonl=src_jsonl if cwd_changed else None,
        src_tag=src_tag,
        dst_cwd_abs=dst_cwd_abs,
        session_uuid=session_uuid,
        src_task_dir=src_task_dir if src_task_dir.is_dir() else None,
    )

    print()
    print("=" * 72)
    print("DONE")
    print("=" * 72)
    if tag_note:
        print(f"  {tag_note}")
    print(f"  Resume with:  cd {shlex.quote(dst_cwd_abs)} && claude --resume {session_uuid}")
    if tag_changed:
        print(f"  The session resumes with picker label {dst_tag!r}.")
    print()
    print(f"  After verifying the destination resumes correctly, run this to")
    print(f"  delete the stale source files (script generated for you because")
    print(f"  bash-hard-deny blocks rm of local files from inside CC):")
    print(f"    bash {shlex.quote(str(cleanup_script))}")
    return 0


def rollback_created(created: list[Path], session_dir: Path) -> bool:
    """Remove the paths a failed run created, newest first, printing each.

    `session_dir` (the copied cc-sessions/<tag>/ tree) is removed with its
    contents; any other directory is a parent this run made and is removed
    only if it is empty again; anything else is a file. Python's own file
    operations are used, so a shell hook that blocks `rm` does not apply.
    Returns True when everything was removed; otherwise prints the paths left
    behind for the user to delete and returns False."""
    left: list[Path] = []
    for path in reversed(created):
        if not path.exists():
            continue
        try:
            if path == session_dir:
                shutil.rmtree(path)
            elif path.is_dir():
                if any(path.iterdir()):
                    print(f"  kept {path} (not empty)")
                    continue
                path.rmdir()
            else:
                path.unlink()
        except OSError as e:
            print(f"  could not remove {path}: {e}")
            left.append(path)
            continue
        print(f"  removed {path}")
    if left:
        print("Rollback incomplete. Delete these paths by hand before re-running:")
        for path in left:
            print(f"  {path}")
        return False
    return True


def write_cleanup_script(
    src_session_dir: Path,
    src_jsonl: Path | None,
    src_tag: str,
    dst_cwd_abs: str,
    session_uuid: str,
    src_task_dir: Path | None = None,
) -> Path:
    """Write a cleanup script to /tmp that removes the stale source files.

    src_jsonl is None for rename-only operations (jsonl shared between src and
    dst project keys; deleting it would destroy the live transcript).
    """
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")

    def comment(value: object) -> str:
        # A line break in a name would end the comment and leave the rest as a command.
        return " ".join(str(value).splitlines())

    def remove(label: str, flags: str, target: Path) -> list[str]:
        # Directory and file names are data: quoted so the shell never expands them.
        return [
            "",
            f"echo {shlex.quote(f'Removing {label}: {target}')}",
            f"rm {flags} {shlex.quote(str(target))}",
        ]

    lines = [
        "#!/bin/bash",
        "# Cleanup script generated by move-session.",
        f"# Source session: {comment(src_session_dir)}",
        f"# Destination cwd: {comment(dst_cwd_abs)}",
        f"# Session UUID:   {comment(session_uuid)}",
        "#",
        "# Run ONLY after you have verified the destination resumes correctly:",
        f"#   cd {comment(shlex.quote(dst_cwd_abs))} && claude --resume {comment(session_uuid)}",
        "",
        "set -euo pipefail",
    ]
    lines += remove("source cc-sessions dir", "-rf", src_session_dir)
    if src_jsonl is not None:
        lines += remove("source jsonl", "-f", src_jsonl)
    else:
        lines += [
            "",
            "# No jsonl removal: rename-only kept the same project key, so the",
            "# jsonl IS the destination transcript. Deleting it would destroy",
            "# the live record.",
        ]
    if src_task_dir is not None:
        lines += remove("source task dir", "-rf", src_task_dir)
    lines.append("")
    lines.append('echo "Cleanup complete."')
    lines.append("")
    # mkstemp creates a new owner-only file: it never overwrites another move's script, and
    # nothing another user pre-created in /tmp is ever written to or run.
    fd, name = tempfile.mkstemp(
        prefix=f"move-session-cleanup-{src_tag}-{ts}-", suffix=".sh", dir="/tmp"
    )
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    script_path = Path(name)
    script_path.chmod(0o700)
    return script_path


def print_verify(v: dict) -> None:
    print("VERIFICATION")
    print(f"  src_lines           : {v['src_lines']}")
    print(f"  dst_lines           : {v['dst_lines']}")
    print(f"  json_valid_lines    : {v['json_ok']}")
    print(f"  json_invalid_lines  : {v['json_err']}")
    print(f"  remaining_src_long  : {v['remaining_long']}")
    print(f"  remaining_src_key   : {v['remaining_key']}")
    print(f"  cwd_distinct_in_dst : {v['cwds_in_dst']}")
    if v["cwds_unexpected"]:
        print(f"  cwd_unexpected      : {v['cwds_unexpected']}")
    print(f"  RESULT              : {'PASS' if v['ok'] else 'FAIL'}")
    excluded = v["src_excluded_lines"]
    if excluded:
        print(f"  tombstone lines excluded from src: {excluded}")
    extra = v["src_lines"] - excluded - v["dst_lines"]
    if extra > 0:
        beyond = " beyond its tombstone lines" if excluded else ""
        print(f"  NOTE: src has {extra} more line(s) than dst{beyond}.")
        print("  The extra lines are unexplained. Treat the FAIL as a real divergence between src and dst.")


if __name__ == "__main__":
    sys.exit(main())
