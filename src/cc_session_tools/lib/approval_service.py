"""``ccst gate wait``: ask the approval service for an answer to an offer, and keep what it signs.

The service runs on this machine, asks the user outside the conversation (on a phone, for example) and
signs the answer. It is told the code, the tool names, each call's identifier, the project folder's
name and the offer's binding, never what the call holds. :mod:`hooks.remote_approval` decides whether an answer counts.
"""
from __future__ import annotations

import dataclasses
import datetime
import http.client
import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from hooks import gate_ledger, remote_approval
from hooks.approval import block_lines, line_id
from hooks.confirm_8digit import sole_offer
from hooks.transcript import TranscriptNotFound, in_another_session, load_session, offered_codes

APPROVED, NOT_APPROVED, COULD_NOT_ASK = 0, 1, 2
_POLL_S = 25  # how long the service may hold one status request
_TIMEOUT_S = _POLL_S + 10
_RETRY_S = 3.0
_ASK_ATTEMPTS = 3
_FLUSH_WAIT_S = 5.0  # the transcript can lag behind the message that made the offer
_FLUSH_POLL_S = 0.25
_MAX_REPLY_BYTES = 64 * 1024
_TOOL_RE = re.compile(r"APPROVE (\S+)")

Call = Callable[[str, dict[str, object], str | None], dict[str, object]]


class ServiceError(Exception):
    """The service could not be asked. *lasting*: asking again will not help."""

    def __init__(self, message: str, *, lasting: bool) -> None:
        super().__init__(message)
        self.lasting = lasting


@dataclasses.dataclass(frozen=True, slots=True)
class Request:
    code: str
    ref: str
    tools: tuple[str, ...]
    actions: tuple[str, ...]
    offered_at: datetime.datetime


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None


def read_token(service: remote_approval.Service) -> str:
    try:
        token = service.token_file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise ServiceError(f"cannot read {service.token_file}: {type(exc).__name__}", lasting=True) from exc
    if not token or not token.isascii() or not token.isprintable():
        raise ServiceError(f"{service.token_file} holds no usable token", lasting=True)
    return token


def http_call(service: remote_approval.Service) -> Call:
    """Call an action of *service*. The address was checked to be this machine; no proxy and no
    redirect can send the token elsewhere."""
    token = read_token(service)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    def call(action: str, args: dict[str, object], key: str | None) -> dict[str, object]:
        body = {"args": args} | ({"idempotency_key": key} if key else {})
        request = urllib.request.Request(
            f"{service.url}/v1/actions/{action}", data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with opener.open(request, timeout=_TIMEOUT_S) as response:
                reply = json.loads(response.read(_MAX_REPLY_BYTES))
        except urllib.error.HTTPError as exc:
            raise ServiceError(f"the service answered HTTP {exc.code}", lasting=exc.code < 500) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ServiceError(f"the service did not answer ({type(exc).__name__})", lasting=False) from exc
        except ValueError as exc:
            raise ServiceError("the service's reply is not JSON", lasting=True) from exc
        if not isinstance(reply, dict):
            raise ServiceError("the service's reply is not an object", lasting=True)
        if reply.get("status") != "done":
            error = reply.get("error")
            detail = error if isinstance(error, dict) else {}
            raise ServiceError(
                f"the service {reply.get('status')} the request: {detail.get('message', 'no reason given')}",
                lasting=detail.get("retryable") is not True,
            )
        result = reply.get("result")
        return result if isinstance(result, dict) else {}

    return call


def find_request(session_id: str, code: str) -> Request:
    """What to ask for the offer of *code* in *session_id*. Raises ValueError when the gate would not
    accept that offer, so that the user is never asked in vain."""
    deadline = time.monotonic() + _FLUSH_WAIT_S
    while True:
        try:
            return _find_request(session_id, code)
        except ValueError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(_FLUSH_POLL_S)


def _find_request(session_id: str, code: str) -> Request:
    try:
        turns = load_session(session_id)
    except TranscriptNotFound as exc:
        raise ValueError(f"the session's transcript was not found ({exc})") from exc
    offer, problem = sole_offer(turns, code)
    if offer is None:
        raise ValueError(problem)
    lines = [line for line in block_lines(offer.content, code) or () if "APPROVE" in line]
    calls = [(match[1], line_id(line)) for line in lines if (match := _TOOL_RE.match(line)) and line_id(line)]
    if offered_codes(offer.content) != {code} or not calls or len(calls) != len(lines):
        raise ValueError("the message offering the code does not have the shape the gate accepts")
    offered_at = datetime.datetime.fromisoformat(offer.timestamp.replace("Z", "+00:00"))
    if _now() > offered_at + remote_approval.LIMIT:
        raise ValueError("the offer is more than 30 minutes old: make a new one")
    if in_another_session(session_id, code):
        raise ValueError(f"code {code} also appears in another session: make a new offer")
    return Request(
        code, remote_approval.offer_ref(session_id, code, offer.content),
        tuple(dict.fromkeys(tool for tool, _ in calls)), tuple(dict.fromkeys(action for _, action in calls)),
        offered_at,
    )


def wait(
    request: Request,
    project: str,
    service: remote_approval.Service,
    call: Call,
    *,
    say: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Ask, then wait for the answer. Returns an exit code."""
    deadline = clock() + (request.offered_at + remote_approval.LIMIT - _now()).total_seconds()
    args: dict[str, object] = {
        "actions": list(request.actions), "code": request.code, "project": project, "ref": request.ref,
        "tools": list(request.tools),
    }
    for attempt in range(1, _ASK_ATTEMPTS + 1):
        try:
            result = call("request_approval", args, request.ref)
            break
        except ServiceError as exc:
            # The message may have gone out although the reply was lost, and asking again sends no second one.
            if exc.lasting or attempt == _ASK_ATTEMPTS:
                say(f"Could not ask for approval: {exc}.")
                return COULD_NOT_ASK
            sleep(_RETRY_S)
    if not (result.get("payload") and result.get("signature")):
        result = {}  # asked before: the signed answer comes from the status
    say(f"Asked for approval of code {request.code}. Waiting for the answer.")
    problem = ""
    while result.get("state") not in remote_approval.STATES:
        if clock() >= deadline:
            say(f"No answer to code {request.code} within 30 minutes of the offer{problem}. Make a new offer to ask again.")
            return NOT_APPROVED
        started = clock()
        try:
            result = call("approval_status", {"ref": request.ref, "wait_seconds": _POLL_S}, None)
            problem = ""
        except ServiceError as exc:
            if exc.lasting:
                say(f"Could not get the answer: {exc}.")
                return COULD_NOT_ASK
            result, problem = {}, f" ({exc})"
        # A service that answers at once instead of holding the request must not be flooded.
        if result.get("state") not in remote_approval.STATES and clock() - started < _RETRY_S:
            sleep(_RETRY_S)
    return _keep(request, service, result, say)


def _keep(
    request: Request, service: remote_approval.Service, result: dict[str, object], say: Callable[[str], None]
) -> int:
    payload, signature = str(result.get("payload", "")), str(result.get("signature", ""))
    answer = remote_approval.signed_answer(service, payload, signature, ref=request.ref, code=request.code)
    if answer is None:
        say(f"The answer is not signed by the key in {remote_approval.KEY_ENV_VAR}, or is for another offer. "
            "It was not kept.")
        return COULD_NOT_ASK
    if answer.state == "approved" and answer.actions != frozenset(request.actions):
        say("The service did not show the user the calls in this offer. Its answer was not kept.")
        return COULD_NOT_ASK
    try:
        gate_ledger.record_answer(request.ref, request.code, payload, signature, _now().isoformat())
    except sqlite3.Error as exc:
        say(f"The answer is {answer.state}, but it could not be stored ({exc}), so the gate will not see it. "
            "Run this again.")
        return COULD_NOT_ASK
    if answer.state == "approved" and not remote_approval.in_time(request.offered_at, answer):
        say(f"Code {request.code} was approved more than 30 minutes after the offer. Make a new offer.")
        return NOT_APPROVED
    if answer.state == "approved":
        say(f"Approved: code {request.code}. Make the call again now.")
        return APPROVED
    say(f"Not approved: code {request.code} was {answer.state}. Do not make the call.")
    return NOT_APPROVED
