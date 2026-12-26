"""``ccs --where`` and ``--records`` (spec: cli/ccs-query)."""
from __future__ import annotations

import csv
import dataclasses
import io
import json
from pathlib import Path

import pytest

from cc_session_tools.cli import ccs
from cc_session_tools.lib import session_records, sessions_db
from cc_session_tools.lib.session_query import QueryError, parse
from cc_session_tools.lib.sessions import transcript_dir_for_project


def _reply(reply: str, *tools: str, model: str = "model-a", tokens: tuple[int, int, int, int] = (1, 2, 3, 4)) -> list[dict]:
    """One reply as Claude Code writes it: a line per content block, each with the same id and usage."""
    usage = dict(zip(
        ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), tokens, strict=True,
    ))
    blocks = [{"type": "text", "text": "ok"}, *({"type": "tool_use", "id": t} for t in tools)]
    return [
        {"type": "assistant", "message": {"id": reply, "model": model, "usage": usage, "content": [block]}}
        for block in blocks
    ]


def _typed(text: object, uuid: str | None = None) -> dict:
    return {"type": "user", "uuid": uuid, "cwd": "/home/alice/in-the-path", "message": {"content": text}}


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(tmp_path / "repos"))
    for name in ("CCS_DEFAULT_GLOBAL", "CCS_CCL_DEFAULTS", "CLAUDE_SESSION_TOOLS_PROJ_ROOT"):
        monkeypatch.delenv(name, raising=False)

    def make(
        name: str, lines: list[dict] | None = None, *, project: str = "project-alpha", uuid: str = "",
        note: str = "", machine: str | None = None,
    ) -> None:
        folder = tmp_path / "repos" / project
        (folder / "cc-sessions" / name / "working").mkdir(parents=True, exist_ok=True)
        (folder / "cc-sessions" / name / "working" / "note.md").write_text(note)
        uuid = uuid or f"id-{name}"
        sessions_db.ensure_session_row(folder, name, uuid=uuid, machine=machine)
        if lines is not None:
            transcripts = transcript_dir_for_project(folder)
            transcripts.mkdir(parents=True, exist_ok=True)
            (transcripts / f"{uuid}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))

    (tmp_path / "repos").mkdir()
    return make


def _names(capsys: pytest.CaptureFixture[str], *args: str) -> list[str]:
    capsys.readouterr()
    assert ccs.main(["--global", "--json", "--where", *args]) == 0
    return sorted(r["basename"].split("-", 1)[1] for r in json.loads(capsys.readouterr().out))


def _records(capsys: pytest.CaptureFixture[str], *args: str) -> list[dict]:
    capsys.readouterr()
    assert ccs.main(["--global", "--records", "json", *args]) == 0
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def three(session) -> None:
    session("20261001-prod", [_typed("one"), _typed("two\nthing"), *_reply("r1", "t1", "t2")], note='a "roll back" plan')
    session("20261101-staging", [_typed("say \"hi\" caf\u00e9"), *_reply("r1", model="model-b")], project="project-bravo",
            machine="laptop-a")
    session("20261201-notes")  # no transcript on this machine


@pytest.mark.parametrize(("expression", "found"), [
    ("prod", ["prod"]),
    ("name:prod", ["prod"]),
    ("name:prod OR name:staging", ["prod", "staging"]),
    ("path:project-bravo", ["staging"]),
    ("uuid:id-20261201", ["notes"]),
    ("uuid:20261201", []),
    ("machine:laptop", ["staging"]),
    ("model:model-b", ["staging"]),
    ("msgs:>1", ["prod"]),
    ("msgs:1", ["staging"]),
    ("tools:!=0", ["prod"]),
    ("tools:<=2", ["prod", "staging"]),
    ("tokens:>=10", ["prod", "staging"]),
    ("kb:<100", ["prod", "staging"]),
    ("NOT msgs:>0", ["notes"]),
    ('content:"\\"roll back\\" plan"', ["prod"]),
    ('content:"say \\"hi\\" café"', ["staging"]),
    ('(name:prod OR name:staging) AND content:"roll back" AND msgs:>1', ["prod"]),
    ("name:prod OR name:staging msgs:1", ["prod", "staging"]),  # AND, also implied, binds tighter than OR
    ("(name:prod OR name:staging) msgs:1", ["staging"]),
    ("NOT (name:prod OR name:staging)", ["notes"]),
    ("NOT NOT prod", ["prod"]),
    ("name:OR", []),
    ('"AND"', []),
    ("not", ["notes"]),  # only capitals are operators
    ("content:in-the-path", []),  # the path and the field names on every line are not content
    ("content:cwd OR content:text", []),
    ("content:nthing", []),  # the file holds "two\\nthing", where \\n is a line break
])
def test_expressions(three, capsys: pytest.CaptureFixture[str], expression: str, found: list[str]) -> None:
    assert _names(capsys, expression) == found


@pytest.mark.parametrize(("expression", "why"), [
    ("", "empty"), ("   ", "empty"), ("name:", "needs a value"), ("name: prod", "needs a value"), ("content:(x)", "needs a value"), ('name:""', "needs a value"),
    ('content:"open', "quote is not closed"), ("size:3", "no field 'size'"), ("msgs:many", "needs a number"),
    ("msgs:>", "needs a number"), ("(prod", "not closed"), ("prod)", "no matching ("), ("prod AND", "missing before the end"),
    ("OR prod", "missing before OR"), ("NOT", "missing before the end"), ("()", "missing before )"),
    ("(" * 500 + "prod" + ")" * 500, "levels"), ("NOT " * 500 + "prod", "levels"),
    ("msgs>10", "msgs:>10"), ("tokens_input!=0", "tokens_input:!=0"), ('name:foo"bar"', "touches a word"), ('"a"b', "touches a word"),
])
def test_an_expression_that_cannot_be_read_is_refused(
    session, capsys: pytest.CaptureFixture[str], expression: str, why: str,
) -> None:
    with pytest.raises(QueryError):
        parse(expression)
    assert ccs.main(["--global", "--where", expression]) == 2
    assert why in capsys.readouterr().err


@pytest.mark.parametrize("args", [
    ["prod", "--where", "x"], ["--where", "x", "--contents", "y"], ["--records", "csv", "prod"],
    ["--where", "x", "--group-by", "path"], ["--where", "x", "--limit", "0"],
    ["--records", "csv", "--group-by", "path", "--sort", "alpha"],
])
def test_flags_that_do_not_go_together(session, args: list[str]) -> None:
    assert ccs.main(["--global", *args]) == 2


def test_a_record_counts_each_reply_once(session, capsys: pytest.CaptureFixture[str]) -> None:
    session("20261001-prod", [
        _typed("one"), {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}},
        *_reply("r1", "t1", "t2", tokens=(10, 20, 30, 40)), *_reply("r2", model="model-b", tokens=(1, 2, 3, 4)),
        *_reply("r3", model="<synthetic>", tokens=(0, 0, 0, 0)),
    ], machine="laptop-a")
    (record,) = _records(capsys)
    assert list(record) == list(session_records.FIELDS)
    assert record.pop("kb") > 0
    assert record.pop("path").endswith("/project-alpha") and record.pop("transcript").endswith("/id-20261001-prod.jsonl")
    assert record == {
        "name": "20261001-prod", "uuid": "id-20261001-prod", "machine": "laptop-a", "start": "2026-10-01",
        "opened": None, "active": None, "msgs": 1, "replies": 3, "tools": 2, "tokens_input": 11, "tokens_output": 22,
        "tokens_cache_creation": 33, "tokens_cache_read": 44, "tokens": 110, "models": ["model-a", "model-b"],
    }


def test_a_session_without_a_transcript_has_no_counts(three, capsys: pytest.CaptureFixture[str]) -> None:
    (record,) = _records(capsys, "--where", "notes")
    assert {record[f] for f in session_records.COUNT_FIELDS} == {None}
    assert record["transcript"] is None and record["models"] is None


def test_a_line_cut_short_or_damaged_is_skipped(session, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    session("20261001-prod", [_typed("one")])
    (transcript,) = (tmp_path / "home").rglob("*.jsonl")
    with transcript.open("ab") as file:
        file.write(b'["user"]\n{"type": "user", "mess\xff')
    assert _records(capsys)[0]["msgs"] == 1


@pytest.mark.parametrize("line", [
    {"type": "user", "message": "text"}, _typed([{"type": "text", "text": None}]), _typed(None), _typed([None]),
    {"type": "assistant", "message": {"id": "r9", "usage": {"input_tokens": "5"}, "content": "x", "model": 3}},
    {"type": "assistant", "message": None},
])
def test_a_line_of_an_unexpected_shape_counts_nothing(session, capsys: pytest.CaptureFixture[str], line: dict) -> None:
    session("20261001-prod", [line, _typed("one"), *_reply("r1")])
    (record,) = _records(capsys, "--where", "NOT content:absent", "--emptiness", "exclude")
    assert (record["msgs"], record["tokens"], record["models"]) == (1, 10, ["model-a"])


def test_what_the_user_did_not_type_to_claude_is_no_message(session, capsys: pytest.CaptureFixture[str]) -> None:
    session("20261001-prod", [_typed(text) for text in (
        "<bash-input>ls</bash-input>", "<bash-stdout>x</bash-stdout>", "<task-notification>x", "[Request interrupted by user]",
        "<command-name>/clear</command-name>", "hello",
    )])
    assert _records(capsys)[0]["msgs"] == 1


def test_forks_and_rows_without_a_transcript_are_one_session(session, capsys: pytest.CaptureFixture[str]) -> None:
    shared = [_typed("a", "m1"), *_reply("r1", "t1")]
    session("20261001-prod", shared, uuid="u1")
    session("20261001-prod", [*shared, _typed("needle", "m2"), *_reply("r2", "t2")], uuid="u2")
    session("20261001-prod", uuid="u3")
    (record,) = _records(capsys)
    assert (record["msgs"], record["replies"], record["tools"], record["tokens"]) == (2, 2, 2, 20)
    assert record["uuid"] in ("u1", "u2")
    assert _names(capsys, "content:needle") == ["prod"] and _names(capsys, "NOT content:needle") == []
    assert _names(capsys, "NOT msgs:>0") == [] and _names(capsys, "uuid:u3") == ["prod"]


def test_csv(three, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert ccs.main(["--global", "--records", "csv", "--sort", "alpha"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert [r["name"] for r in rows] == ["20261001-prod", "20261101-staging", "20261201-notes"]
    assert (rows[0]["models"], rows[0]["tokens"], rows[2]["tokens"]) == ("model-a", "10", "")


def test_nothing_found(session, capsys: pytest.CaptureFixture[str]) -> None:
    session("20261001-prod")
    assert _records(capsys, "--where", "x") == []
    assert ccs.main(["--global", "--records", "csv", "--where", "x"]) == 0
    assert capsys.readouterr().out.strip() == ",".join(session_records.FIELDS)
    assert ccs.main(["--global", "--where", "x or y"]) == 1
    assert "operators are in capitals" in capsys.readouterr().err


def test_a_folder_without_sessions_is_an_error(
    session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    for args in (["--records", "csv"], ["--where", "x"], ["--global", "--records", "csv"]):
        assert ccs.main(args) == 1
        assert "no cc-sessions/ in current" in (err := capsys.readouterr().err) or "no sessions found" in err


def test_null_output_and_the_picker(
    three, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    capsys.readouterr()
    assert ccs.main(["--global", "--null", "--where", "prod OR staging"]) == 0
    assert len(capsys.readouterr().out.rstrip("\0").split("\0")) == 2
    offered = []
    monkeypatch.setattr(ccs, "_maybe_pick_and_resume", lambda results, _global: offered.extend(results) or 7)
    assert ccs.main(["--global", "--where", "prod"]) == 7
    assert [r.basename for r in offered] == ["20261001-prod"]


def test_group_by(three, session, capsys: pytest.CaptureFixture[str]) -> None:
    session("20261002-more", _reply("r2", tokens=(1, 1, 1, 1)))
    session("20261003-moved", [*_reply("r2", tokens=(1, 1, 1, 1))])  # the same reply again
    session("20261004-gone", project="project-charlie")
    rows = _records(capsys, "--group-by", "path")
    assert [(r["path"].rsplit("/", 1)[1], r["sessions"], r["counted"], r["tokens"]) for r in rows] == [
        ("project-alpha", 4, 3, 14), ("project-bravo", 1, 1, 10), ("project-charlie", 1, 0, None),
    ]
    assert rows[2]["kb"] is None
    assert {r["models"] for r in _records(capsys, "--group-by", "models")} == {"model-a", None, "model-b"}
    assert [r["sessions"] for r in _records(capsys, "--group-by", "msgs", "--limit", "1")] == [2]


def test_the_other_filters_and_the_order_apply(three, capsys: pytest.CaptureFixture[str]) -> None:
    def names(*args: str) -> list[str]:
        return [r["name"].split("-", 1)[1] for r in _records(capsys, *args)]

    assert names() == ["notes", "staging", "prod"]
    assert names("--since", "2026-10-15", "--limit", "1") == ["notes"]
    assert names("--before", "20261101") == ["prod"]
    assert names("--emptiness", "exclude", "--sort", "alpha") == ["prod", "staging", "notes"]


def test_the_orders(session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    names = ["20261001-a", "20261002-b", "20261003-c"]
    for name in names:
        session(name)
    seconds = {"opened": (3, 1, 2), "active": (1, 3, 2), "update": (2, 3, 1)}
    collect = ccs._collect_session_rows
    monkeypatch.setattr(ccs, "_collect_session_rows", lambda is_global: [
        dataclasses.replace(
            row, last_opened=float(seconds["opened"][names.index(row.basename)]),
            last_active=float(seconds["active"][names.index(row.basename)]),
        )
        for row in collect(is_global)
    ])
    monkeypatch.setattr(ccs, "_get_session_update_mtime", lambda folder: seconds["update"][names.index(folder.name)])
    found = {
        order: "".join(r["name"][-1] for r in _records(capsys, "--order-by", order))
        for order in ("start", "opened", "active", "update")
    }
    assert found == {"start": "cba", "opened": "acb", "active": "bca", "update": "bac"}


def test_empty_and_hook_sessions(session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ccs, "_is_hook_session", lambda name: name.endswith("hook"))
    transcripts = {"20261001-work": [_typed("a")], "20261002-empty": [_typed("<command-name>/clear")], "20261003-hook": [_typed("b")]}
    for name, lines in transcripts.items():
        session(name, lines)
        sessions_db.write_tag(f"id-{name}", name.split("-", 1)[1])
    assert _names(capsys, "20261", "--emptiness", "only") == ["empty"]
    assert _names(capsys, "20261", "--emptiness", "exclude") == ["hook", "work"]
    assert _names(capsys, "20261", "--exclude-hooks") == ["empty", "work"]


def test_days_zero_means_today(three, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    ccs.main(["--global", "--days", "0"])
    assert "prod" not in capsys.readouterr().out


def test_cheap_terms_run_before_a_transcript_is_read(three, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_path: Path) -> None:
        raise AssertionError("read a transcript")

    monkeypatch.setattr(session_records, "_read_counts", refuse)
    assert ccs.main(["--global", "--json", "--where", "msgs:>1 AND name:nothing"]) == 0
    assert ccs.main(["--global", "--json", "--where", "msgs:>1 OR name:20"]) == 0


def test_large_working_files_are_skipped_but_not_transcripts(session, capsys: pytest.CaptureFixture[str]) -> None:
    session("20261001-prod", [_typed("needle")], note="x" * 5000)
    session("20261002-other", [], note="needle" + "x" * 5000)
    assert _names(capsys, "content:needle", "--max-file-size", "0.001") == ["prod"]
    assert _names(capsys, "content:needle") == ["other", "prod"]
