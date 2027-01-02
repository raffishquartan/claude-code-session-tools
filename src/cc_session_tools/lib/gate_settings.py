"""The gate's settings as the user wrote them, for a command that a session runs.

Claude Code gives the hook the ``env`` of the user's settings. A command gets its environment from the session, which
can put other values there without a code: another data folder, another list of gated tools, another service. So
``ccst gate wait`` takes these variables from the settings files, which the gate protects, and ignores the rest.
"""
from __future__ import annotations

import json
import os
import pwd
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Every variable that changes what the gate asks for, where it keeps it, or whom it believes.
PREFIXES = (
    "CCST_CONFIRM_8DIGIT", "CCST_ENFORCE_8DIGIT", "CCST_GATE_", "CCST_MARKERS_DIR", "CCST_DATA_HOME", "NOTIFY_EMAIL",
)
# Only an administrator can write these. What they set wins over the user's own file. Managed settings that come from a device
# policy or a server are in no file that a command can read.
MANAGED_FILES = (
    Path("/Library/Application Support/ClaudeCode/managed-settings.json"),
    Path("/etc/claude-code/managed-settings.json"),
)


class Unusable(ValueError):
    """Why the settings cannot be taken from the files."""


def account_home() -> Path:
    """The home folder of the account, whatever ``HOME`` says."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def _gate_variables(path: Path) -> dict[str, str]:
    """The gate's variables in the settings file *path*. Raises Unusable."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {path} ({type(exc).__name__})") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Unusable(f"{path} is not JSON") from exc
    env = data.get("env", {}) if isinstance(data, dict) else None
    if not isinstance(env, dict):
        raise Unusable(f"{path} does not hold settings with an env block")
    found = {name: value for name, value in env.items() if name.startswith(PREFIXES)}
    if wrong := [name for name, value in found.items() if not isinstance(value, str)]:
        raise Unusable(f"{path}: {', '.join(wrong)} must be a string")
    return found


@contextmanager
def applied() -> Iterator[None]:
    """Run with the gate's variables from the settings files in place of the environment's. Raises
    Unusable when they cannot be read, or when ``HOME`` would lead to other files."""
    home = account_home()
    if os.path.realpath(Path.home()) != os.path.realpath(home):
        raise Unusable(f"HOME is not {home}, the home folder of this account")
    wanted: dict[str, str] = {}
    for path in (home / ".claude" / "settings.json", *MANAGED_FILES):
        wanted |= _gate_variables(path)
    before = {name: value for name, value in os.environ.items() if name.startswith(PREFIXES)}
    try:
        for name in before:
            del os.environ[name]
        os.environ.update(wanted)
        yield
    finally:
        for name in wanted:
            os.environ.pop(name, None)
        os.environ.update(before)
