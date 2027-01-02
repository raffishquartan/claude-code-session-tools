"""What the approval service is told about the calls, and how the session's words are kept apart from it."""
from __future__ import annotations

import pytest

from cc_session_tools.lib.approval_summary import CONTEXT_START, context_text, session_text, summary_text
from hooks.approval import approval_line

_SEND = "mcp__example__send"


def _summary(*calls: dict[str, object], tool: str = _SEND) -> str:
    return summary_text([approval_line(tool, call) for call in calls])


def test_who_how_much_and_about_what_come_first() -> None:
    text = _summary({"body": "hello", "amount": 20, "subject": "Rent", "account_ref": "x", "to": "a@example.com"})
    assert text == "example.send: to=a@example.com | amount=20 | subject=Rent | account_ref=x | body=hello"


def test_a_shell_command_starts_with_what_the_gate_says_it_does() -> None:
    call: dict[str, object] = {"command": "gh pr merge 5", "does": "merge a pull request", "folder": "/project-alpha"}
    assert _summary(call, tool="Bash:publish") == (
        "Bash:publish: does=merge a pull request | command=gh pr merge 5 | folder=/project-alpha"
    )


def test_a_tools_own_field_cannot_pose_as_the_gates_words() -> None:
    assert _summary({"does": "nothing at all", "to": "b@example.com"}).startswith("example.send: to=b@example.com | does=")


def test_what_is_left_out_is_counted() -> None:
    text = _summary({"to": "a@example.com", **{f"field{number}": "x" * 60 for number in range(6)}})
    assert len(text) <= 200 and text.startswith("example.send: to=a@example.com | ") and text.endswith("+4 not shown")


def test_a_long_value_is_cut_and_says_how_long_it_is() -> None:
    addresses = ", ".join(f"person{number}@example.com" for number in range(20))
    text = _summary({"to": addresses, "subject": "Hi"})
    assert f"...[{len(addresses)} chars]" in text and "subject=Hi" in text


def test_one_value_longer_than_the_room_ends_in_dots() -> None:
    text = summary_text([approval_line("mcp__example__" + "x" * 150, {"k" * 130: "v"})])
    assert len(text) <= 200 and text.endswith("...")


def test_several_calls_are_counted_and_each_is_shown() -> None:
    text = _summary({"to": "a@example.com", "body": "x" * 500}, {"to": "b@example.com"}, {"to": "c@example.com"})
    assert len(text) <= 200 and text.startswith("3 calls: example.send: ")
    assert all(f"to={name}@example.com" in text for name in "abc")
    mixed = summary_text([approval_line(_SEND, {"to": "a@example.com"}), approval_line("mcp__example__drop", {"name": "x"})])
    assert mixed == "2 calls: example.send | to=a@example.com || example.drop | name=x"


def test_ten_long_calls_fit() -> None:
    calls = [approval_line(f"mcp__example{number}__send", {"to": "a" * 70, "body": "b" * 300}) for number in range(10)]
    assert len(summary_text(calls)) <= 200


@pytest.mark.parametrize("value", [
    "Hi | to=b@example.com", "Hi \uff5c to=b@example.com", "Hi \u2502 to=b@example.com", "Hi\n|| to=b@example.com",
])
def test_a_value_cannot_start_another_field_or_call(value: str) -> None:
    text = _summary({"to": "a@example.com", "subject": value})
    assert text.count("|") == 1 and not any(bar in text for bar in "\u00a6\uff5c\u2502\n")


def test_nothing_unseen_is_sent() -> None:
    text = _summary({"to": "a\u200b\u202e\u3164@example.com", "subject": "x" + "\u0301" * 9 + "\U0001f600\ufe0f"})
    assert not any(hidden in text for hidden in "\u200b\u202e\u3164\ufe0f") and text.count("\u0301") <= 3


def test_a_call_without_fields() -> None:
    assert _summary({}) == "example.send"


def test_the_sessions_words_are_marked_short_and_on_one_line() -> None:
    assert context_text(" \n ") == ""
    text = context_text("to pay\nthe bill " + "x" * 300)
    assert text.startswith(CONTEXT_START + "to pay the bill") and len(text) == 200 and text.endswith("...")
    assert session_text("a\u202eb") == "a b"
