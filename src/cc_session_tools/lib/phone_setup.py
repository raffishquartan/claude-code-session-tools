"""``ccst gate setup-phone``: turns on approval from the phone, with questions in a terminal.

What it writes decides whom the gate believes, so only the user may run it: it refuses without a terminal, below Claude Code and over SSH, and
the ``gate-config`` kind asks for a code for a command that runs it. It writes the settings of the account's own home folder, never prints
another value of them, and never prints or copies the token.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import secrets
import shutil
import sqlite3
import stat
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

from cc_session_tools.lib import approval_service, gate_settings, safe_write, sessions_db, settings_env, terminal
from cc_session_tools.lib.confirm_gate_exceptions import SHELL_ACTIONS_ENV_VAR, parse_shell_kinds
from cc_session_tools.lib.paths import data_home
from hooks import remote_approval

COMMAND = "ccst gate setup-phone"
GUIDE = "docs/approve-from-your-phone.md"
DEFAULT_URL = "http://127.0.0.1:8765"
_DECLINED = "phone-approval-offer"  # a key of the install_sync table
_KIND = "gate-config"
_KEY_START = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
_KEY_BYTES = 32
_TRIES = 3
_TEST_LIMIT_S = 5 * 60.0
_TEST_PAUSE_S = 3.0
_INTRO = (
    "With an approval service of your own on this machine, you can answer the 8-digit gate on your phone instead of typing the code. "
    f"This is optional, and ccst does not contain such a service: {GUIDE} says what one must do. "
    "Your phone then gets the session's name and a short summary of each call, which can hold recipients, amounts and message text."
)

Say = Callable[[str], None]


class Problem(Exception):
    """Why the setup stopped, as a sentence for the user."""


# ---------- whether it may run ----------


def refusal() -> str | None:
    """Why the setup cannot run here, or None."""
    if not terminal.can_ask() or terminal.below_claude():
        return (
            "only you can set this up, in a terminal that Claude Code did not start: it decides whose answers the gate believes. "
            f"Open a terminal and run: {COMMAND}"
        )
    if terminal.over_ssh():
        return (
            "this terminal is an SSH session, which Claude Code can open to this machine too. Use a local terminal, in a window on the machine "
            f"itself. Without one, {GUIDE} has the settings to write by hand"
        )
    home = gate_settings.account_home()
    if os.path.realpath(Path.home()) != os.path.realpath(home):
        return f"HOME is not {home}, the home folder of this account"
    return None


def _settings_file() -> Path:
    return gate_settings.account_home() / ".claude" / "settings.json"


def _read(path: Path) -> str | None:
    """None when there is no such file."""
    try:
        return path.read_bytes().decode()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise Problem(f"{path} cannot be read ({type(exc).__name__})") from exc


def _strings(path: Path, text: str | None) -> dict[str, str]:
    try:
        env = settings_env.read("{}" if text is None else text)
    except settings_env.Unusable as exc:
        raise Problem(f"{path} {exc}. Correct it first") from exc
    return {name: value for name, value in env.items() if isinstance(value, str)}


def _managed_variables() -> dict[str, str]:
    """What an administrator's settings files set, which wins over the user's."""
    found: dict[str, str] = {}
    for path in gate_settings.MANAGED_FILES:
        found |= _strings(path, _read(path))
    return found


def _managed() -> bool:
    """Whether an administrator's settings name the service."""
    return not set(remote_approval.ENV_VARS).isdisjoint(_managed_variables())


# ---------- the offer of `ccst upgrade` ----------


def declined() -> bool:
    if not sessions_db.default_db_path().exists():
        return False
    try:
        conn = sessions_db.connect(readonly=True)
        try:
            return conn.execute("SELECT 1 FROM install_sync WHERE key = ?", (_DECLINED,)).fetchone() is not None
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return False


def _remember_declined() -> None:
    conn = sessions_db.connect()
    try:
        now = sessions_db._now_iso()
        conn.execute("INSERT OR REPLACE INTO install_sync (key, value, updated_at, created_at) VALUES (?, 'declined', ?, ?)", (_DECLINED, now, now))
        conn.commit()
    finally:
        conn.close()


def to_offer() -> bool:
    """Whether `ccst upgrade` asks about it: not where it cannot run, when it is set already, or after a no."""
    if refusal() is not None or declined():
        return False
    try:
        path = _settings_file()
        known = _strings(path, _read(path))
        return not (_managed() or known.get(remote_approval.URL_ENV_VAR) or known.get(remote_approval.KEY_ENV_VAR))
    except Problem:
        return False  # the health check says what is wrong with the file


def offer(say: Say = print) -> None:
    say(_INTRO)
    answer = terminal.ask("Do you have such a service and want to set it up now? [y]es, [n]o and do not ask again, Enter to decide later: ").lower()
    if answer in ("y", "yes"):
        run(say)
    elif answer in ("n", "no"):
        _remember_declined()
        say(f"Not set up, and not asked again. Later: {COMMAND}")
    else:
        say(f"Not set up. At any time: {COMMAND}")


# ---------- the questions ----------


def _key_problem(key: str) -> str:
    """Why *key* is no ssh-ed25519 public key, or an empty string."""
    words = key.split()
    if "PRIVATE KEY" in key:
        return "that is the private key. It must stay with the service. Give the content of the file that ends in .pub"
    if len(words) < 2 or words[0] != "ssh-ed25519":
        return "a public key of this kind starts with ssh-ed25519 and a space"
    try:
        blob = base64.b64decode(words[1], validate=True)
    except (binascii.Error, ValueError):
        return "the key is damaged or not complete"
    if not blob.startswith(_KEY_START) or len(blob) != len(_KEY_START) + _KEY_BYTES:
        return "the key is damaged or not complete"
    return ""


def _from_file(given: str) -> str:
    """The content of the .pub file that *given* names, or *given* itself."""
    if not given.endswith(".pub") or given.startswith("ssh-"):
        return given
    try:
        return Path(given).expanduser().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise Problem(f"{given} cannot be read ({type(exc).__name__})") from exc


def _ask_until_good(question: str, problem_of: Callable[[str], str], say: Say, default: str = "") -> str:
    for _ in range(_TRIES):
        given = _from_file(terminal.ask(question)) or default
        if not given:
            break
        if not (problem := problem_of(given)):
            return given
        say(f"Not usable: {problem}.")
    raise Problem("nothing was changed")


def _check_token_file(path: Path, say: Say) -> None:
    """Its content is not looked at here. Raises Problem."""
    try:
        found = os.stat(path)
    except OSError as exc:
        raise Problem(
            f"there is no token that can be used in {path} ({exc.strerror}). Save the token that the service expects there, readable by you only "
            f"(chmod 600), and run {COMMAND} again. Nothing was changed"
        ) from exc
    if not stat.S_ISREG(found.st_mode) or found.st_uid != os.getuid():
        raise Problem(f"{path} must be a regular file of your own. Nothing was changed")
    if not found.st_size:
        raise Problem(f"{path} is empty. Save the service's token there. Nothing was changed")
    if stat.S_IMODE(found.st_mode) & 0o077:
        if not terminal.yes(f"Others on this machine may be able to read the token file {path}. Make it readable by you only?"):
            raise Problem(f"the token file must be readable by you only: chmod 600 {path}. Nothing was changed")
        path.chmod(0o600)
    say(f"Token file: {path}, readable by you only.")


def _wanted(known: Mapping[str, str], say: Say) -> dict[str, str]:
    """The variables to set, from the answers. Raises Problem."""
    old_url = known.get(remote_approval.URL_ENV_VAR, "")
    default = DEFAULT_URL if remote_approval.url_problem(old_url) else old_url
    url = _ask_until_good(f"Address of the service [{default}]: ", remote_approval.url_problem, say, default)
    key = _ask_until_good("Public key of the service (the line that starts with ssh-ed25519, or the path of its .pub file): ", _key_problem, say)
    # The comment after a key can be a name, and nothing needs it.
    values = {remote_approval.URL_ENV_VAR: url.rstrip("/"), remote_approval.KEY_ENV_VAR: " ".join(key.split()[:2])}
    managed, kinds = _managed_variables().get(SHELL_ACTIONS_ENV_VAR), known.get(SHELL_ACTIONS_ENV_VAR, "")
    if managed is not None:
        if _KIND not in parse_shell_kinds(managed).kinds:
            say(
                f"Your administrator's managed settings set {SHELL_ACTIONS_ENV_VAR} without {_KIND}, and only they can change that. Until they add it, "
                "a session can change the gate's settings without a code, and put in a key of its own."
            )
    elif _KIND not in parse_shell_kinds(kinds).kinds:
        values[SHELL_ACTIONS_ENV_VAR] = f"{kinds.strip().strip(',')},{_KIND}".lstrip(",")
    return values


# ---------- writing ----------


def _keep_copy(target: Path, text: str) -> Path:
    folder = data_home() / "settings-backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    copy = folder / f"{datetime.now().strftime('%Y.%m.%d-%H%M%S-%f')}-{target.name}"
    descriptor = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(text.encode())
    return copy


def _write(path: Path, old: str | None, new: str, say: Say) -> None:
    """Raises Problem."""
    target = Path(os.path.realpath(path))
    try:
        if old is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(new.encode())
            say(f"Made {path}.")
            return
        copy = _keep_copy(target, old)
        safe_write.replace(target, old.encode(), new.encode())
    except (safe_write.Changed, FileExistsError) as exc:
        raise Problem(f"{path} was changed meanwhile, so it was left as it is. Run {COMMAND} again") from exc
    except OSError as exc:
        raise Problem(f"{path} was not changed ({exc.strerror})") from exc
    say(f"Changed {path}. Copy of what it was: {copy}")


def _change(path: Path, old: str | None, known: Mapping[str, str], values: Mapping[str, str], say: Say) -> None:
    """Show the change, ask, write. Raises Problem."""
    try:
        new = settings_env.changed("{}\n" if old is None else old, values)
    except settings_env.Unusable as exc:
        raise Problem(f"{path} {exc}. Nothing was changed") from exc
    if new == old:
        say(f"{path} has these settings already.")
        return
    lines = []
    for name, value in values.items():
        if known.get(name) != value:
            lines += [f'  - "{name}": {json.dumps(known[name])}'] if name in known else []
            lines.append(f'  + "{name}": {json.dumps(value)}')
    say("\n".join([f"\nIn the env block of {path}:", *lines, "Nothing else in the file changes."]))
    if SHELL_ACTIONS_ENV_VAR in values:
        say(f"{_KIND} makes a session ask for a code before it changes the gate's settings. Without it, a session could put in a key of its own.")
    if not terminal.yes("Make this change? A copy of the file is kept."):
        raise Problem("nothing was changed")
    _write(path, old, new, say)


# ---------- the test request ----------


def test_request(
    service: remote_approval.Service, call: approval_service.Call, say: Say, *, clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Ask the service for an answer that is for no call and is not kept, so that it can approve nothing. Returns whether an answer with
    a good signature came."""
    ref, code, action = secrets.token_hex(32), f"{secrets.randbelow(10**8):08}", secrets.token_hex(12)
    args: dict[str, object] = {
        "actions": [action], "digits": code, "ref": ref, "session": '"ccst gate setup-phone"',
        "summary": "Test of the setup. Nothing runs, whatever you answer.",
    }
    try:
        result = call("request_approval", args, ref)
        say(f"Sent a test request with code {code}. Answer it on your phone. Waiting up to {_TEST_LIMIT_S / 60:.0f} minutes; Ctrl-C stops.")
        deadline = clock() + _TEST_LIMIT_S
        try:
            while not (result.get("state") in remote_approval.STATES and result.get("payload")):
                if clock() >= deadline:
                    approval_service.close(call, ref, typed=False)
                    say("No answer came. Look whether the service could reach your phone.")
                    return False
                started = clock()
                result = call("approval_status", {"ref": ref, "wait_seconds": 20}, None)
                if clock() - started < _TEST_PAUSE_S and result.get("state") not in remote_approval.STATES:
                    sleep(_TEST_PAUSE_S)
        except KeyboardInterrupt:
            approval_service.close(call, ref, typed=False)
            say("\nStopped. The request was taken back.")
            return False
    except approval_service.ServiceError as exc:
        say(f"The test did not work: {exc}. {GUIDE} has a table of errors.")
        return False
    answer = remote_approval.signed_answer(service, str(result.get("payload")), str(result.get("signature")), ref=ref, code=code)
    if answer is None:
        say("The answer is not signed by the key that you gave: the public key and the service's private key are not a pair.")
        return False
    if answer.state not in ("approved", "declined"):
        say(f"The request ended without an answer from you: {answer.state}.")
        return False
    if answer.actions != {action}:
        say("The answer is for other calls than the one asked about: correct the service.")
        return False
    say(f"The test worked: you {answer.state} it, and the signature is right.")
    return True


def _try_out(env: Mapping[str, str], say: Say) -> bool:
    """Raises Problem."""
    parsed = remote_approval.parse_settings(env)
    if parsed.service is None:
        raise Problem(parsed.problem)
    try:
        call = approval_service.http_call(parsed.service)
    except approval_service.ServiceError as exc:
        raise Problem(str(exc)) from exc
    return test_request(parsed.service, call, say)


# ---------- the whole setup ----------


def _setup(say: Say) -> bool:
    path = _settings_file()
    old = _read(path)
    known = _strings(path, old)
    if _managed():
        raise Problem("your administrator's managed settings name the service, and only they can change that")
    present = remote_approval.parse_settings(known)
    if present.service is not None:
        say(f"Approval from the phone is on, through {present.service.url}.")
        answer = terminal.ask("[t]est it, [c]hange it, Enter to leave it as it is: ").lower()
        if answer in ("t", "test"):
            return _try_out(known, say)
        if answer not in ("c", "change"):
            return True
    elif present.problem:
        say(f"The present settings are not right: {present.problem}.")
    token_file = Path(known.get(remote_approval.TOKEN_FILE_ENV_VAR, "").strip() or remote_approval.DEFAULT_TOKEN_FILE).expanduser()
    _check_token_file(token_file, say)
    values = _wanted(known, say)
    _change(path, old, known, values, say)
    good = _try_out({**known, **values}, say)
    say("Sessions that start from now on use it.")
    if not good:
        say(f"To test it again: {COMMAND}. {'A code typed in the conversation still works.' if present.typed_codes else ''}".rstrip())
    return good


def run(say: Say = print) -> int:
    """Returns an exit code: 1 when it is not set up or the test did not work."""
    if (reason := refusal()) is not None:
        say(f"Not done: {reason}.")
        return 1
    try:
        return 0 if _setup(say) else 1
    except Problem as exc:
        say(f"Stopped: {exc}.")
    except KeyboardInterrupt:
        say("\nStopped.")
    return 1


def main(say: Say = print) -> int:
    """`ccst gate setup-phone`."""
    say(_INTRO)
    return run(say)
