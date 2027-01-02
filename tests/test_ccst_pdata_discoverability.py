"""`ccst pdata` output shapes, --format on read verbs, field errors and help text."""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib.pdata import service
from cc_session_tools.lib.refs import Ref

_PROJECT = "project-alpha"
_BASE = "id,record_group,content,file_path,created_at,updated_at,version,deleted_at"


@pytest.fixture
def env(tmp_path, monkeypatch) -> dict[str, str]:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "project-db"))
    return os.environ.copy()


@pytest.fixture
def record(env) -> service.Record:
    """One record in `notes`, which has sender:TEXT and amount:INTEGER."""
    for name, sql_type, description in (
        ("sender", "TEXT", "who sent it"), ("amount", "INTEGER", None),
    ):
        service.schema_add_field(
            project=Ref("project", _PROJECT), record_group="notes", field_name=name, sql_type=sql_type,
            description=description, default=None,
        )
    return service.add_record(
        project=Ref("project", _PROJECT), record_group="notes", content="hello", file_path=None,
        fields={"sender": "alice"}, created_at=100,
    )


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "pdata", *args,
         "--project", f"project:{_PROJECT}"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent), env=env,
    )


def _out(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stderr
    return result.stdout


def _fails(result: subprocess.CompletedProcess[str]) -> list[str]:
    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    return result.stderr.splitlines()


def _contents() -> list[str]:
    return [r.content for r in service.list_records(project=Ref("project", _PROJECT), record_group="notes")]


# ---------- table output is unchanged ----------


def test_get_table_output_is_unchanged(env, record):
    header = (
        "id                                    record_group  content  file_path  created_at  "
        "updated_at  version  deleted_at  sender  amount"
    )
    rule = (
        "------------------------------------  ------------  -------  ---------  ----------  "
        "----------  -------  ----------  ------  ------"
    )
    row = (
        f"{record.id}  notes         hello               100         "
        "100         1                    alice         "
    )
    assert _out(_run(env, "get", "--id", record.id)) == f"{header}\n{rule}\n{row}\n"


def test_schema_show_table_output_is_unchanged(env, record):
    base = "".join(f"base      {name:<20} {'':<10} \n" for name in _BASE.split(","))
    assert _out(_run(env, "schema", "show", "--group", "notes")) == (
        base
        + "extension sender               TEXT       who sent it\n"
        + "extension amount               INTEGER    \n"
    )


def test_schema_list_table_output_is_unchanged(env, record):
    out = _out(_run(env, "schema", "list"))
    assert out.startswith("notes  rows=1      ext=yes updated=")
    assert out.count("\n") == 1


# ---------- --format on read verbs ----------


def test_get_json_is_a_one_element_array_matching_list(env, record):
    got = json.loads(_out(_run(env, "get", "--id", record.id, "--format", "json")))
    listed = json.loads(_out(_run(env, "list", "--group", "notes", "--format", "json")))
    assert got == listed
    assert len(got) == 1
    assert list(got[0]) == [*_BASE.split(","), "sender", "amount"]


def test_get_csv_is_header_and_one_row(env, record):
    assert _out(_run(env, "get", "--id", record.id, "--format", "csv")) == (
        f"{_BASE},sender,amount\n{record.id},notes,hello,,100,100,1,,alice,\n"
    )


def test_get_json_of_missing_record_prints_nothing(env, record):
    result = _run(env, "get", "--id", "40090682-d73d-4958-a608-000000000000", "--format", "json")
    assert result.returncode == 1
    assert result.stdout == ""


@pytest.mark.parametrize("verb", ["list", "query"])
def test_record_csv_has_header_and_no_blank_line(env, record, verb):
    assert _out(_run(env, verb, "--group", "notes", "--format", "csv")) == (
        f"{_BASE},sender,amount\n{record.id},notes,hello,,100,100,1,,alice,\n"
    )


@pytest.mark.parametrize("verb", ["list", "query"])
def test_empty_record_csv_keeps_the_header(env, record, verb):
    out = _out(_run(env, verb, "--group", "letters", "--format", "csv"))
    assert out == f"{_BASE}\n"


def test_schema_list_json(env, record):
    (group,) = json.loads(_out(_run(env, "schema", "list", "--format", "json")))
    assert list(group) == ["record_group", "row_count", "max_updated_at", "has_extension_table"]
    assert group["has_extension_table"] is True
    assert group["max_updated_at"] == 100


def test_schema_list_csv_booleans(env, record):
    service.add_record(
        project=Ref("project", _PROJECT), record_group="plain", content="x", file_path=None, fields={},
        created_at=200,
    )
    assert _out(_run(env, "schema", "list", "--format", "csv")) == (
        "record_group,row_count,max_updated_at,has_extension_table\n"
        "notes,1,100,true\n"
        "plain,1,200,false\n"
    )


def test_empty_schema_list(env):
    assert _out(_run(env, "schema", "list", "--format", "json")) == "[]\n"
    assert _out(_run(env, "schema", "list", "--format", "csv")) == (
        "record_group,row_count,max_updated_at,has_extension_table\n"
    )


def test_schema_show_json(env, record):
    columns = json.loads(_out(_run(env, "schema", "show", "--group", "notes", "--format", "json")))
    assert list(columns[0]) == ["source", "name", "type", "description", "added_at"]
    sender = next(c for c in columns if c["name"] == "sender")
    assert (sender["source"], sender["type"], sender["description"]) == (
        "extension", "TEXT", "who sent it",
    )


def test_schema_show_csv(env, record):
    out = _out(_run(env, "schema", "show", "--group", "notes", "--format", "csv"))
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0] == ["source", "name", "type", "description", "added_at"]
    assert [r[1] for r in rows[1:]] == [*_BASE.split(","), "sender", "amount"]


# ---------- field errors ----------

_SEE = f"see: ccst pdata schema show --project project:{_PROJECT} --group notes"
_REGISTER = (
    f"register: ccst pdata schema add-field --project project:{_PROJECT} --group notes --field NAME:TYPE"
)
_REGISTERED = "registered fields: sender (TEXT), amount (INTEGER)"


def _add_fields(env, group: str, *fields: str) -> subprocess.CompletedProcess[str]:
    flags = [arg for field in fields for arg in ("--field", field)]
    return _run(env, "add", "--group", group, "--content", "new", *flags)


def test_unregistered_field_on_add(env, record):
    assert _fails(_add_fields(env, "notes", "recipient=bob", "cc=carol")) == [
        "ccst pdata: unregistered field(s) for group 'notes': 'cc', 'recipient'",
        _REGISTERED, _SEE, _REGISTER,
    ]
    assert _contents() == ["hello"]


def test_unregistered_field_on_update(env, record):
    result = _run(env, "update", "--id", record.id, "--version", "1", "--field", "zz=1")
    assert _fails(result) == [
        "ccst pdata: unregistered field(s) for group 'notes': 'zz'", _REGISTERED, _SEE, _REGISTER,
    ]


def test_unregistered_field_on_group_without_fields(env):
    service.add_record(
        project=Ref("project", _PROJECT), record_group="notes", content="x", file_path=None, fields={},
    )
    assert _fails(_add_fields(env, "notes", "recipient=bob"))[1] == "registered fields: (none)"


@pytest.mark.parametrize(("name", "advice"), [
    ("content", "use --content"),
    ("file_path", "use --file"),
    ("created_at", "use --created-at (add only)"),
    ("id", "pdata sets it"),
    ("deleted_at", "pdata sets it"),
])
def test_base_column_as_field_points_to_its_flag(env, record, name, advice):
    lines = _fails(_add_fields(env, "notes", f"{name}=x"))
    assert lines[3:] == [f"'{name}' is a base column, not an extension field: {advice}"]


@pytest.mark.parametrize(("name", "line"), [
    ("my-field", "'my-field' is not a valid field name (lowercase letters, digits and "
                 "underscores, starting with a letter)"),
    ("Sender", "'Sender' is not a valid field name (lowercase letters, digits and "
               "underscores, starting with a letter)"),
    ("record_id", "'record_id' is reserved by pdata"),
])
def test_name_add_field_rejects_is_not_suggested(env, record, name, line):
    assert _fails(_add_fields(env, "notes", f"{name}=x"))[3:] == [line]


def test_register_is_suggested_after_the_other_hints(env, record):
    assert _fails(_add_fields(env, "notes", "content=x", "recipient=bob"))[3:] == [
        "'content' is a base column, not an extension field: use --content", _REGISTER,
    ]


def test_mistyped_group_is_reported_and_not_created(env, record):
    assert _fails(_add_fields(env, "noets", "sender=x")) == [
        "ccst pdata: unregistered field(s) for group 'noets': 'sender'",
        "group 'noets' does not exist; existing groups: notes",
        f"see: ccst pdata schema list --project project:{_PROJECT}",
    ]
    assert [g["record_group"] for g in service.schema_list(project=Ref("project", _PROJECT))] == ["notes"]


def test_field_on_first_record_of_an_empty_store(env):
    assert _fails(_add_fields(env, "notes", "sender=x"))[1] == (
        "group 'notes' does not exist; existing groups: (none)"
    )


def test_unknown_where_field_lists_valid_fields(env, record):
    result = _run(env, "query", "--group", "notes", "--where", "zz = 1")
    assert _fails(result) == [
        "ccst pdata: unknown --where field 'zz' for group 'notes'; valid fields: "
        "content, created_at, file_path, updated_at, sender, amount",
    ]


# ---------- help ----------


def _leaf_parsers(parser: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
    subactions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subactions:
        return [parser]
    return [leaf for child in subactions[0].choices.values() for leaf in _leaf_parsers(child)]


def _pdata_leaves() -> list[argparse.ArgumentParser]:
    (nouns,) = [
        a for a in ccst._build_parser()._actions if isinstance(a, argparse._SubParsersAction)
    ]
    return _leaf_parsers(nouns.choices["pdata"])


def test_every_pdata_verb_describes_its_output(monkeypatch):
    monkeypatch.setenv("COLUMNS", "80")
    leaves = _pdata_leaves()
    assert len(leaves) >= 20
    for leaf in leaves:
        text = leaf.format_help()
        assert "\nOutput:" in text, leaf.prog
        too_long = [line for line in text.splitlines() if len(line) > 90]
        assert not too_long, (leaf.prog, too_long)
