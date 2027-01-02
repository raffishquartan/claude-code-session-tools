"""Approval by a signed answer from outside the conversation.

An approval service on this machine asks the user, on a phone for example, and signs the answer with
a key no session can read. ``ccst gate wait`` fetches the answer and stores it in ``gate.db``; this
module reads it back. The session can write that row itself, so only the signature counts.
"""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
from collections.abc import Mapping
from pathlib import Path

from hooks import gate_ledger

URL_ENV_VAR = "CCST_GATE_BROKER_URL"
TOKEN_FILE_ENV_VAR = "CCST_GATE_BROKER_TOKEN_FILE"
KEY_ENV_VAR = "CCST_GATE_BROKER_KEY"
TYPED_ENV_VAR = "CCST_GATE_TYPED_CODES"
ENV_VARS = (URL_ENV_VAR, TOKEN_FILE_ENV_VAR, KEY_ENV_VAR)
DEFAULT_TOKEN_FILE = "~/.config/ccst/ccst-gate-broker-token-file"

SIGNATURE_NAMESPACE = "ccst-approval"
LIMIT = datetime.timedelta(minutes=30)  # between the offer and the answer
MAX_CALLS = 10  # in one request to the service
# The final ones. Only "approved" approves. The client itself can bring about the last two.
STATES = ("approved", "declined", "expired", "cancelled", "approved_via_terminal")
_SIGNER = "approval-service"
# Fixed paths: a session can change PATH for what it starts, but not replace these.
_SSH_KEYGEN = (Path("/usr/bin/ssh-keygen"), Path("/bin/ssh-keygen"))
_VERIFY_TIMEOUT_S = 3
_KEY_RE = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}")


@dataclasses.dataclass(frozen=True, slots=True)
class Service:
    url: str
    token_file: Path
    key: str


@dataclasses.dataclass(frozen=True, slots=True)
class Settings:
    """What the settings say. *service* is None when it is off or wrongly set, and *problem* says what
    is wrong."""

    service: Service | None
    problem: str
    typed_codes: bool


@dataclasses.dataclass(frozen=True, slots=True)
class Answer:
    """*actions*: the identifiers of the calls the service asked the user about."""

    state: str
    decided_at: datetime.datetime
    actions: frozenset[str]


def in_time(offered: datetime.datetime, answer: Answer) -> bool:
    return offered <= answer.decided_at <= offered + LIMIT


def parse_settings(env: Mapping[str, str]) -> Settings:
    wanted = env.get(TYPED_ENV_VAR, "").strip().lower()
    if wanted not in ("", "on", "off"):
        # Whoever set it meant to change something, so the strict reading is the safe one.
        return Settings(None, f"{TYPED_ENV_VAR} must be on or off", False)
    typed = wanted != "off"
    values = {name: env.get(name, "").strip() for name in (URL_ENV_VAR, KEY_ENV_VAR)}
    if not any(values.values()):
        problem = "" if typed else f"{TYPED_ENV_VAR} is off but no approval service is set"
        return Settings(None, problem, typed)
    if missing := [name for name, value in values.items() if not value]:
        return Settings(None, f"{', '.join(missing)} not set", typed)
    if problem := url_problem(values[URL_ENV_VAR]):
        return Settings(None, f"{URL_ENV_VAR} {problem}", typed)
    # A comment after the key is usual in a .pub file, and is dropped.
    key = " ".join(values[KEY_ENV_VAR].split()[:2])
    if not _KEY_RE.fullmatch(key):
        return Settings(None, f"{KEY_ENV_VAR} is not an ssh-ed25519 public key", typed)
    if ssh_keygen() is None:
        return Settings(None, "ssh-keygen is not installed in /usr/bin, so no answer can be checked", typed)
    url = values[URL_ENV_VAR].rstrip("/")
    token_file = Path(env.get(TOKEN_FILE_ENV_VAR, "").strip() or DEFAULT_TOKEN_FILE).expanduser()
    return Settings(Service(url, token_file, key), "", typed)


def url_problem(url: str) -> str:
    """Why *url* is no address of a service, or an empty string."""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return "is not a URL"
    if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "::1") or port is None:
        return "must be http://127.0.0.1:PORT, an address on this machine"
    if parts.username or parts.path.strip("/") or parts.query or parts.fragment:
        return "must hold only the address and port"
    return ""


def ssh_keygen() -> Path | None:
    return next((path for path in _SSH_KEYGEN if path.exists()), None)


def offer_ref(session_id: str, code: str, offer: str) -> str:
    """What an answer is bound to: this message, in this session."""
    bound = json.dumps([session_id, code, offer], ensure_ascii=False)
    return hashlib.sha256(bound.encode("utf-8", "surrogatepass")).hexdigest()


def signed_answer(service: Service, payload: str, signature: str, *, ref: str, code: str) -> Answer | None:
    """The answer in *payload*, if the service signed it and it is for *ref* and *code*."""
    if not _signature_holds(service.key, payload, signature):
        return None
    try:
        data = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("ref") != ref or data.get("code") != code:
        return None
    state, decided, actions = data.get("state"), data.get("decided_at"), data.get("actions")
    if state not in STATES or not isinstance(decided, str) or not isinstance(actions, list):
        return None
    try:
        decided_at = datetime.datetime.fromisoformat(decided.replace("Z", "+00:00"))
    except ValueError:
        return None
    return Answer(str(state), decided_at, frozenset(map(str, actions))) if decided_at.tzinfo else None


def _signature_holds(key: str, payload: str, signature: str) -> bool:
    tool = ssh_keygen()
    if tool is None:
        return False
    # The key goes through a pipe: in a file, another process could swap it before it is read.
    signers, write_end = os.pipe()
    try:
        with os.fdopen(write_end, "wb") as pipe:
            pipe.write(f'{_SIGNER} namespaces="{SIGNATURE_NAMESPACE}" {key}\n'.encode())
        with tempfile.NamedTemporaryFile("w", prefix="ccst-gate-", encoding="utf-8") as signature_file:
            signature_file.write(signature)
            signature_file.flush()
            done = subprocess.run(
                [str(tool), "-Y", "verify", "-f", f"/dev/fd/{signers}", "-I", _SIGNER, "-n", SIGNATURE_NAMESPACE,
                 "-s", signature_file.name],
                input=payload.encode(), capture_output=True, timeout=_VERIFY_TIMEOUT_S, check=False,
                pass_fds=(signers,),
            )
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        os.close(signers)
    return done.returncode == 0


def report_typed(ref: str, code: str) -> None:
    """Start a process that tells the service the code was typed, and do not wait for it: the gate
    makes no network call itself. Isolated mode (-I) keeps the current folder and PYTHONPATH out of it."""
    subprocess.Popen(
        [sys.executable, "-I", "-m", "cc_session_tools.lib.approval_service", ref, code],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        cwd="/",
    )


def stored_answer(service: Service, *, ref: str, code: str) -> Answer | None:
    row = gate_ledger.answer_for(ref)
    return signed_answer(service, *row, ref=ref, code=code) if row else None
