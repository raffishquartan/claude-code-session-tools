from __future__ import annotations

import json

import pytest

from cc_session_tools.lib.confirm_gate_exceptions import (
    ExceptionRule,
    describe_rule,
    parse_exceptions,
)


def test_unset_means_no_rules_and_no_error() -> None:
    parsed = parse_exceptions(None)
    assert parsed.rules == ()
    assert parsed.error is None


def test_blank_means_no_rules_and_no_error() -> None:
    parsed = parse_exceptions("   ")
    assert parsed.rules == ()
    assert parsed.error is None


def test_valid_rules_parse() -> None:
    raw = json.dumps(
        [
            {"tool": "mcp__example__place_order", "marker": "example_active"},
            {
                "tool": "mcp__example__send_message",
                "marker": "example_notify",
                "field_equals_env": {"recipient": "EXAMPLE_CHAT_ID"},
            },
            {
                "tool": "mcp__example__send_mail",
                "marker": "example_report",
                "field_prefix": {"subject": "[Report] "},
            },
            {"tool": "mcp__example__send_mail", "self_send": True},
        ]
    )
    parsed = parse_exceptions(raw)
    assert parsed.error is None
    assert parsed.rules == (
        ExceptionRule(tool="mcp__example__place_order", marker="example_active"),
        ExceptionRule(
            tool="mcp__example__send_message",
            marker="example_notify",
            field_equals_env=(("recipient", "EXAMPLE_CHAT_ID"),),
        ),
        ExceptionRule(
            tool="mcp__example__send_mail",
            marker="example_report",
            field_prefix=(("subject", "[Report] "),),
        ),
        ExceptionRule(tool="mcp__example__send_mail", self_send=True),
    )


def test_marker_and_self_send_together_are_valid() -> None:
    parsed = parse_exceptions(
        json.dumps([{"tool": "mcp__example__send_mail", "marker": "m", "self_send": True}])
    )
    assert parsed.error is None
    assert parsed.rules == (
        ExceptionRule(tool="mcp__example__send_mail", marker="m", self_send=True),
    )


def test_empty_array_is_valid_and_has_no_rules() -> None:
    parsed = parse_exceptions("[]")
    assert parsed.error is None
    assert parsed.rules == ()


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ("not json", "not valid JSON"),
        ('{"tool": "mcp__example__a", "marker": "m"}', "must be a JSON array"),
        ('["mcp__example__a"]', "entry 0 is not an object"),
        ('[{"tool": "mcp__example__a"}]', "needs \"marker\" or \"self_send\""),
        ('[{"marker": "m"}]', "\"tool\" must be a non-empty string"),
        ('[{"tool": "", "marker": "m"}]', "\"tool\" must be a non-empty string"),
        ('[{"tool": 3, "marker": "m"}]', "\"tool\" must be a non-empty string"),
        ('[{"tool": "mcp__example__a", "marker": "m", "colour": 1}]', "unknown key"),
        ('[{"tool": "mcp__example__a", "marker": "a/b"}]', "plain file name"),
        ('[{"tool": "mcp__example__a", "marker": ".."}]', "plain file name"),
        ('[{"tool": "mcp__example__a", "marker": ""}]', "plain file name"),
        ('[{"tool": "mcp__example__a", "marker": 5}]', "plain file name"),
        ('[{"tool": "mcp__example__a", "self_send": false}]', "\"self_send\" must be true"),
        ('[{"tool": "mcp__example__a", "self_send": "yes"}]', "\"self_send\" must be true"),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_prefix": {}}]',
            "\"field_prefix\" must be a non-empty object",
        ),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_prefix": ["subject"]}]',
            "\"field_prefix\" must be a non-empty object",
        ),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_prefix": {"subject": ""}}]',
            "non-empty strings",
        ),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_equals_env": {"to": 1}}]',
            "non-empty strings",
        ),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_equals_env": {}}]',
            "\"field_equals_env\" must be a non-empty object",
        ),
        ('[{"tool": "mcp__example__a", "marker": null}]', "plain file name"),
        ('[{"tool": "mcp__example__a", "marker": "m", "self_send": null}]', "\"self_send\" must be true"),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_prefix": null}]',
            "\"field_prefix\" must be a non-empty object",
        ),
        (
            '[{"tool": "mcp__example__a", "marker": "m", "field_equals_env": null}]',
            "\"field_equals_env\" must be a non-empty object",
        ),
        ("[" * 100_000, "not valid JSON"),
    ],
)
def test_invalid_values_yield_no_rules_and_an_error(raw: str, fragment: str) -> None:
    parsed = parse_exceptions(raw)
    assert parsed.rules == ()
    assert parsed.error is not None
    assert fragment in parsed.error


def test_deeply_nested_json_yields_no_rules_and_an_error() -> None:
    # Which check refuses it depends on the interpreter: some give up parsing, some (3.14 on
    # Linux) parse it and reject the entry.
    parsed = parse_exceptions("[" * 100_000 + "]" * 100_000)
    assert parsed.rules == ()
    assert parsed.error is not None


def test_one_bad_entry_disables_every_rule() -> None:
    raw = json.dumps(
        [
            {"tool": "mcp__example__a", "marker": "m"},
            {"tool": "mcp__example__b", "marker": "m", "unexpected": True},
        ]
    )
    parsed = parse_exceptions(raw)
    assert parsed.rules == ()
    assert parsed.error is not None
    assert "entry 1" in parsed.error


def test_describe_rule_names_every_condition() -> None:
    rule = ExceptionRule(
        tool="mcp__example__a",
        marker="m",
        self_send=True,
        field_equals_env=(("recipient", "EXAMPLE_CHAT_ID"),),
        field_prefix=(("subject", "[Report] "),),
    )
    text = describe_rule(rule)
    assert text.startswith("mcp__example__a: ")
    assert "marker m" in text
    assert "self-send" in text
    assert "recipient == $EXAMPLE_CHAT_ID" in text
    assert "subject starts with '[Report] '" in text
