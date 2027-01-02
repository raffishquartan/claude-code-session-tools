"""``ccst gate wait``: ask the approval service for an answer to an offer, and keep what it signs.

The service runs on this machine, asks the user outside the conversation (on a phone, for example) and
signs the answer. It is told the code, the session's name, a summary of the calls, the session's own reason,
each call's identifier and the offer's binding. :mod:`hooks.remote_approval` decides whether an answer counts.

Run as a program with a binding and a code, it tells the service that the code was typed in the conversation.
"""
from __future__ import annotations

import dataclasses
import datetime
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from cc_session_tools.lib.approval_summary import context_text, plain_text, session_text, summary_text
from hooks import gate_ledger, remote_approval
from hooks.approval import block_lines, line_id
from hooks.confirm_8digit import NeedsCode, classify, settings_from_env, sole_offer
from hooks.transcript import (
    TranscriptNotFound,
    find_recent_8digit,
    in_another_session,
    load_session,
    offered_codes,
)

APPROVED, NOT_APPROVED, COULD_NOT_ASK = 0, 1, 2
_POLL_S = 25  # how long the service may hold one status request
_TIMEOUT_S = _POLL_S + 10
_RETRY_S = 3.0
_ASK_ATTEMPTS = 3
_FLUSH_WAIT_S = 5.0  # the transcript can lag behind the message that made the offer
_FLUSH_POLL_S = 0.25
_MAX_REPLY_BYTES = 64 * 1024
_TYPED = "approved_via_terminal"

Call = Callable[[str, dict[str, object], str | None], dict[str, object]]


class ServiceError(Exception):
    """The service could not be asked. *lasting*: asking again will not help."""

    def __init__(self, message: str, *, lasting: bool) -> None:
        super().__init__(message)
        self.lasting = lasting


@dataclasses.dataclass(frozen=True, slots=True)
class Request:
    """*summary*: what the calls do, in the gate's words."""

    session_id: str
    code: str
    ref: str
    summary: str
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


def find_request(session_id: str, code: str, *, typed_codes: bool = True) -> Request:
    """What to ask for the offer of *code* in *session_id*. Raises ValueError when the gate would not
    accept that offer, so that the user is never asked in vain."""
    deadline = time.monotonic() + _FLUSH_WAIT_S
    while True:
        try:
            return _find_request(session_id, code, typed_codes)
        except ValueError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(_FLUSH_POLL_S)


def _find_request(session_id: str, code: str, typed_codes: bool) -> Request:
    try:
        turns = load_session(session_id)
    except TranscriptNotFound as exc:
        raise ValueError(f"the session's transcript was not found ({exc})") from exc
    offer, problem = sole_offer(turns, code)
    if offer is None:
        raise ValueError(problem)
    if typed_codes and (typed := find_recent_8digit(turns)) is not None and typed[0] == code:
        raise ValueError(f"the user has typed code {code} in the conversation: make the call")
    lines = list(dict.fromkeys(line for line in block_lines(offer.content, code) or () if "APPROVE" in line))
    if offered_codes(offer.content) != {code} or not lines or not all(map(line_id, lines)):
        raise ValueError("the message offering the code does not have the shape the gate accepts")
    if len(lines) > remote_approval.MAX_CALLS:
        raise ValueError(
            f"the offer holds {len(lines)} calls, and at most {remote_approval.MAX_CALLS} can be approved on the phone: "
            "make offers of fewer calls"
        )
    calls = [_made_again(line, session_id) for line in lines]
    offered_at = datetime.datetime.fromisoformat(offer.timestamp.replace("Z", "+00:00"))
    if _now() > offered_at + remote_approval.LIMIT:
        raise ValueError("the offer is more than 30 minutes old: make a new one")
    if in_another_session(session_id, code):
        raise ValueError(f"code {code} also appears in another session: make a new offer")
    return Request(
        session_id, code, remote_approval.offer_ref(session_id, code, offer.content),
        summary_text([(call.name, call.tool_input) for call in calls]),
        tuple(line_id(line) for line in lines), offered_at,
    )


def _made_again(line: str, session_id: str) -> NeedsCode:
    """The call behind an approval line, classified anew. A session can write both the line and the kept call,
    so the gate must come to this very line from the call: the line's identifier is a hash of it, and the
    tool must be one the user's settings gate."""
    try:
        call = json.loads(gate_ledger.offered_call(line_id(line), _now()) or "null")
    except ValueError:
        call = None
    if isinstance(call, dict):
        need = classify({**call, "session_id": session_id}, *settings_from_env())
        if isinstance(need, NeedsCode) and need.line == line:
            return need
    raise ValueError(
        "the offer was not made by the gate, or has changed since: it cannot make one of its lines again. Make a new "
        "offer and send it unchanged"
    )


def objection(request: Request) -> str:
    """Why the offer no longer stands, or an empty string while it does."""
    try:
        return sole_offer(load_session(request.session_id), request.code)[1]
    except TranscriptNotFound:
        return ""  # moved or not readable just now; the gate looks again before the call


def _typed_and_used(ref: str) -> bool:
    try:
        return gate_ledger.request_closed(ref)
    except sqlite3.Error:
        return False  # locked just now: looked at again in the next round


def close(call: Call, ref: str, *, typed: bool) -> str:
    """Take the request back. Returns its state, which is the user's answer if that came first."""
    args: dict[str, object] = {"ref": ref}
    if typed:
        args["reason"] = _TYPED
    return str(call("cancel_approval", args, f"{'typed' if typed else 'cancel'}-{ref}").get("state", ""))


def _session_words(kept: str) -> tuple[str, str] | None:
    """The session's name and its reason in a kept request, or None when the row does not hold them."""
    try:
        words = json.loads(kept)
    except ValueError:
        return None
    if not isinstance(words, dict):
        return None
    session, context = words.get("session"), words.get("context")
    return (session, context) if isinstance(session, str) and isinstance(context, str) else None


def asked_text(kept: str) -> str:
    """A kept request as one line for ``ccst gate log --asked``. A session can write the row, so nothing in it reaches the terminal as it is."""
    words = _session_words(kept)
    if words is None:
        return "unreadable"
    said = context_text(words[1])
    summary = plain_text(str(json.loads(kept).get("summary", "")))
    return f"{session_text(words[0])}  {summary}{f'  ({said})' if said else ''}"


def _ask(
    request: Request, session: str, context: str, call: Call, say: Callable[[str], None], sleep: Callable[[float], None]
) -> dict[str, object] | None:
    """The service's reply to the request, or None when it could not be asked."""
    words = json.dumps({"session": session, "context": context, "summary": request.summary})
    try:
        # Kept before asking, so that a code typed at any moment from now on closes the request.
        kept, first = gate_ledger.record_request(
            request.ref, request.session_id, request.code, words, _now().isoformat()
        )
        # A second run repeats the session's words of the first. All else comes from the calls, never from the row.
        session, context = _session_words(kept) or (session, context)
        args: dict[str, object] = {
            "actions": list(request.actions), "digits": request.code, "ref": request.ref,
            "session": session_text(session), "summary": request.summary,
        }
        if said := context_text(context):
            args["context"] = said
        for attempt in range(1, _ASK_ATTEMPTS + 1):
            try:
                return call("request_approval", args, request.ref)
            except ServiceError as exc:
                # The message may have gone out although the reply was lost, and asking again sends no second one.
                if exc.lasting or attempt == _ASK_ATTEMPTS:
                    say(f"Could not ask for approval: {exc}.")
                    if exc.lasting and first and attempt == 1:  # else an earlier request may be open
                        gate_ledger.forget_request(request.ref)
                    return None
                sleep(_RETRY_S)
    except sqlite3.Error as exc:
        say(f"Could not ask for approval: the request could not be stored ({exc}).")
    return None


def wait(
    request: Request,
    session: str,
    context: str,
    service: remote_approval.Service,
    call: Call,
    *,
    say: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Ask, then wait for the answer. *session* and *context* are the session's words, the summary is the
    gate's. Returns an exit code."""
    deadline = clock() + (request.offered_at + remote_approval.LIMIT - _now()).total_seconds()
    result = _ask(request, session, context, call, say, sleep)
    if result is None:
        return COULD_NOT_ASK
    if not (result.get("payload") and result.get("signature")):
        result = {}  # asked before: the signed answer comes from the status
    say(f"Asked for approval of code {request.code}: {request.summary}\nWaiting for the answer.")
    problem = ""
    answered_late = False
    while result.get("state") not in remote_approval.STATES:
        typed = _typed_and_used(request.ref)
        withdrawn = "" if typed else objection(request)
        if typed or withdrawn or clock() >= deadline:
            try:
                state = close(call, request.ref, typed=typed)
            except ServiceError as exc:
                state, problem = "", f" ({exc})"
            if typed:
                say(f"Code {request.code} was typed in the conversation and used. Nothing more is asked on the phone.")
                return NOT_APPROVED
            if withdrawn:
                say(f"The request for code {request.code} was withdrawn: {withdrawn}. Do not make the call.")
                return NOT_APPROVED
            if answered_late or state not in ("approved", "declined"):
                say(f"No answer to code {request.code} within 30 minutes of the offer{problem}. "
                    "Make a new offer to ask again.")
                return NOT_APPROVED
            answered_late = True  # at the last moment: fetch it, for a short while
            deadline += _TIMEOUT_S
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
        say("The service's answer is for other calls than the ones in this offer. It was not kept.")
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
    if answer.state == _TYPED:
        say(f"The request for code {request.code} was closed because the code was typed in the conversation. "
            "This approves nothing by itself: the gate reads the typed code.")
        return NOT_APPROVED
    say(f"Not approved: code {request.code} was {answer.state}. Do not make the call.")
    return NOT_APPROVED


def report_typed(ref: str, code: str, service: remote_approval.Service, call: Call) -> None:
    """Tell the service that *code* was typed. If the user answered on the phone first, keep that answer, so
    that a refusal still stops the other calls of the offer."""
    for attempt in range(1, _ASK_ATTEMPTS + 1):
        try:
            if close(call, ref, typed=True) == "declined":
                answer = call("approval_status", {"ref": ref, "wait_seconds": 0}, None)
                payload, signature = str(answer.get("payload", "")), str(answer.get("signature", ""))
                if remote_approval.signed_answer(service, payload, signature, ref=ref, code=code) is not None:
                    gate_ledger.record_answer(ref, code, payload, signature, _now().isoformat())
            return
        except ServiceError as exc:
            if exc.lasting or attempt == _ASK_ATTEMPTS:
                raise
        time.sleep(_RETRY_S)


def main(argv: list[str]) -> int:
    ref, code = argv
    service = remote_approval.parse_settings(os.environ).service
    if service is None:
        return COULD_NOT_ASK
    try:
        report_typed(ref, code, service, http_call(service))
    except ServiceError as exc:
        print(f"the request was not closed: {exc}", file=sys.stderr)
        return COULD_NOT_ASK
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
