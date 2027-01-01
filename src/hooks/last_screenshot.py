"""UserPromptSubmit hook: resolve the user's latest screenshot for ">lss".

When a submitted prompt contains the token ">lss", inject the absolute path of
the newest screenshot plus a note telling Claude whether to read it. Text only;
the image enters context only if Claude then calls Read. Always exits 0.

In a ccd/ccr session (``CLD_SESSION_DIR``) the screenshot is also copied to the
session's ``working/`` folder as ``lss-MESG<N>-<original name>``, so that it
outlives the screenshot folder. N is the number that the reply to this message
will have, where replies start with a numbered ``RESP<N>`` header. The copy never
replaces an existing file.

The screenshot directory comes from the ``CCST_SCREENSHOT_DIR`` environment
variable, which may list several directories separated by ``os.pathsep`` - the
first that exists wins. That allows one value to be shared across machines whose
screenshot directories necessarily differ (``~/Desktop`` on macOS,
``/mnt/c/Users/<user>/.../Screenshots`` under WSL) when settings.json is synced
between them verbatim. If ">lss" is used while it is unset, a visible message is
printed to stderr (which CC surfaces to the user) so they can set it.
"""
from __future__ import annotations

import contextlib
import filecmp
import json
import os
import re
import shutil
import signal
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import FrameType

_TOKEN = re.compile(r"(?<![A-Za-z0-9])>lss(?![A-Za-z0-9])")
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
_STALE_SECONDS = 10 * 60
# Together well below the hook's 5 second timeout, so the note is still emitted when both block.
_READ_LIMIT_SECONDS = 1.0
_COPY_LIMIT_SECONDS = 3.0
_REPLY_HEADER = re.compile(r"^#{70}\nRESP(\d{1,6}) - ", re.MULTILINE)
_FENCE = re.compile(r"\s*(`{3,}|~{3,})(.*)")


def find_token(text: str) -> bool:
    """True if the prompt contains a standalone ">lss" token."""
    return _TOKEN.search(text) is not None


def resolve_screenshot_dir() -> Path | None:
    """The configured screenshot directory, or None if unset.

    ``CCST_SCREENSHOT_DIR`` may hold several directories separated by
    ``os.pathsep``, in which case the first one that exists wins. This exists so
    a single value can be shared across machines: settings.json is synced
    verbatim between them, but a screenshot directory is inherently
    machine-specific (``~/Desktop`` on macOS,
    ``/mnt/c/Users/<user>/.../Screenshots`` under WSL). Listing both lets the
    same synced config work on either without a per-machine override.

    A single path keeps behaving exactly as before, including when it does not
    exist - callers distinguish "unset" from "set but missing" and report them
    differently, so a lone bad path must still resolve rather than become None.
    """
    raw = os.environ.get("CCST_SCREENSHOT_DIR")
    if not raw:
        return None

    candidates = [Path(p) for p in raw.split(os.pathsep) if p]
    if not candidates:
        return None

    for candidate in candidates:
        # os.path.isdir, not Path.is_dir: the latter raises on some Python
        # versions when a parent folder may not be searched.
        if os.path.isdir(candidate):
            return candidate

    # None exist: fall back to the first, so the existing "configured but
    # missing" diagnostic still names a concrete path for the user to fix.
    return candidates[0]


def newest_screenshot(directory: Path) -> Path | None:
    """The newest image file in ``directory`` by mtime, or None."""
    images = [
        p for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in _IMAGE_SUFFIXES
    ]
    if not images:
        return None
    return max(images, key=lambda p: p.stat().st_mtime)


def session_working_dir() -> Path | None:
    """The current ccd/ccr session's ``working/`` folder, or None outside one."""
    session_dir = Path(os.environ.get("CLD_SESSION_DIR", ""))
    if not session_dir.is_absolute() or session_dir.parent.name != "cc-sessions":
        return None
    return session_dir / "working"


def _open_owner_only(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def _same_content(shot: Path, existing: Path) -> bool:
    """True if ``existing`` is a readable file with the same bytes as ``shot``."""
    try:
        return existing.is_file() and filecmp.cmp(shot, existing, shallow=False)
    except PermissionError:
        return False


def _outside_code(text: str) -> str:
    """*text* without its fenced code blocks; one that is never closed runs to the end."""
    kept: list[str] = []
    fence = ""
    for line in text.split("\n"):
        found = _FENCE.match(line)
        if fence:
            if found and found[1].startswith(fence) and not found[2].strip():
                fence = ""
        elif found:
            fence = found[1]
        else:
            kept.append(line)
    return "\n".join(kept)


def _reply_text(line: bytes) -> tuple[str, bool]:
    """The text of an assistant record in the session's own conversation, and whether it ends a reply."""
    try:
        record = json.loads(line)
    except ValueError:
        return "", False  # a line that is still being written
    if not isinstance(record, dict) or record.get("type") != "assistant" or record.get("isSidechain"):
        return "", False
    message = record.get("message")
    if not isinstance(message, dict):
        return "", False
    content = message.get("content")
    texts = [block.get("text") for block in content if isinstance(block, dict)] if isinstance(content, list) else [content]
    return "\n".join(text for text in texts if isinstance(text, str)), message.get("stop_reason") == "end_turn"


def message_number(transcript: Path) -> int | None:
    """The number the reply to the current message will have: one above the highest so far.

    1 when no reply is finished yet, and None when the replies so far have no numbered header.
    """
    highest, replied = 0, False
    try:
        lines = transcript.open("rb")
    except FileNotFoundError:
        return 1  # Claude Code creates it with the first message
    with lines:
        for line in lines:
            # Parsing every line of a long session would take too long.
            if b'"assistant"' in line and (b"RESP" in line or b"end_turn" in line):
                text, finished = _reply_text(line)
                replied |= finished
                highest = max([highest, *map(int, _REPLY_HEADER.findall(_outside_code(text)))])
    return highest + 1 if highest or not replied else None


def copy_prefix(transcript: object) -> str:
    """What the name of a copy starts with, for the hook input's ``transcript_path``."""
    number = None
    if isinstance(transcript, str) and transcript:
        with contextlib.suppress(OSError), _time_limit(_READ_LIMIT_SECONDS):
            number = message_number(Path(transcript))
    return "lss" if number is None else f"lss-MESG{number}"


def copy_to_session(shot: Path, working_dir: Path, prefix: str = "lss") -> Path:
    """Copy ``shot`` to ``working_dir`` as ``<prefix>-<name>`` and return the copy's path.

    An existing copy with identical content is returned as it is. A name taken
    by anything else is left alone and the next numeric suffix is tried. Raises
    OSError if the copy cannot be made, leaving no partial file.
    """
    working_dir.mkdir(exist_ok=True)
    target = working_dir / f"{prefix}-{shot.name}"
    suffix = 1
    while True:
        try:
            # Exclusive creation: cannot replace a file, even one created a moment ago.
            dst = open(target, "xb", opener=_open_owner_only)
            break
        except FileExistsError:
            if _same_content(shot, target):
                return target
            suffix += 1
            target = working_dir / f"{prefix}-{shot.stem}-{suffix}{shot.suffix}"
    try:
        with dst, shot.open("rb") as src:
            shutil.copyfileobj(src, dst)
            shot_stat = os.fstat(src.fileno())
    except OSError:
        target.unlink()
        raise
    # Some mounted file systems refuse to set times; the copy itself is still good.
    with contextlib.suppress(OSError):
        os.utime(target, ns=(shot_stat.st_atime_ns, shot_stat.st_mtime_ns))
    return target


@contextlib.contextmanager
def _time_limit(seconds: float) -> Iterator[None]:
    """Raise TimeoutError (an OSError) in the block once ``seconds`` have passed.

    Reading a cloud-backed file that is not downloaded can block for a long time.
    No limit applies where the platform has no interval timer.
    """
    if not hasattr(signal, "setitimer"):
        yield
        return

    def out_of_time(_signum: int, _frame: FrameType | None) -> None:
        raise TimeoutError(f"took longer than {seconds:g} seconds")

    previous = signal.signal(signal.SIGALRM, out_of_time)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _format_age(age_seconds: float) -> str:
    minutes = int(age_seconds // 60)
    if minutes < 1:
        return "less than a minute ago"
    return f"{minutes}m ago"


def build_context(
    *,
    path: Path | None,
    age_seconds: float | None,
    dir_configured: bool,
    copy: Path | None = None,
    copy_failed: bool = False,
) -> str:
    """The additional-context note injected for a ">lss" prompt."""
    if not dir_configured:
        return (
            '[last-screenshot] The message contains ">lss" but no screenshot '
            "directory is configured. Set the CCST_SCREENSHOT_DIR environment "
            "variable to the folder where screenshots are saved."
        )
    if path is None:
        return (
            '[last-screenshot] The message contains ">lss" but no screenshot '
            "was found in the configured directory."
        )
    note = (
        '[last-screenshot] The user\'s message contains ">lss". If they are '
        f"asking you to look at their latest screenshot, it is at {path} "
        f"(taken {_format_age(age_seconds or 0)}). If they are only discussing "
        'the ">lss" feature itself, ignore this and do not read the file.'
    )
    if (age_seconds or 0) > _STALE_SECONDS:
        note += (
            f" Note: this screenshot is older than {_STALE_SECONDS // 60} min - "
            "confirm it is the one they meant."
        )
    if copy is not None:
        note += f" A copy is kept with this session at {copy}."
    elif copy_failed:
        note += " It could not be copied to this session's working folder, so no copy was saved."
    return note


def _emit(context: str) -> None:
    json.dump(
        {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": context,
        }},
        sys.stdout,
    )


def main(argv: list[str] | None = None) -> int:
    try:
        data = json.loads(sys.stdin.read())
    except json.JSONDecodeError:
        return 0

    prompt = str(data.get("prompt", ""))
    if not prompt or not find_token(prompt):
        return 0

    directory = resolve_screenshot_dir()
    if directory is None or not os.path.isdir(directory):
        print(
            "⚠ [last-screenshot] >lss used but CCST_SCREENSHOT_DIR is not set "
            "(or is not a directory). Set it to your screenshots folder.",
            file=sys.stderr,
        )
        _emit(build_context(path=None, age_seconds=None, dir_configured=False))
        return 0

    try:
        shot = newest_screenshot(directory)
        age = None if shot is None else time.time() - shot.stat().st_mtime
    except OSError as exc:
        print(f"⚠ [last-screenshot] Could not read {directory}: {exc}", file=sys.stderr)
        _emit(
            '[last-screenshot] The message contains ">lss" but the screenshot '
            f"directory {directory} could not be read: {exc}"
        )
        return 0

    copy: Path | None = None
    copy_failed = False
    working_dir = session_working_dir()
    if shot is not None and working_dir is not None:
        prefix = copy_prefix(data.get("transcript_path"))
        try:
            with _time_limit(_COPY_LIMIT_SECONDS):
                copy = copy_to_session(shot, working_dir, prefix)
        except OSError as exc:
            copy_failed = True
            print(
                f"⚠ [last-screenshot] Could not copy {shot} to {working_dir}: {exc}",
                file=sys.stderr,
            )

    _emit(build_context(
        path=shot, age_seconds=age, dir_configured=True, copy=copy, copy_failed=copy_failed,
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
