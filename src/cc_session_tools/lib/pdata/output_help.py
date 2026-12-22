"""The `Output:` section of each `ccst pdata` verb's --help, and the formatter that shows it."""
from __future__ import annotations

import argparse

_RECORD_KEYS = """\
Record keys: id, record_group, content, file_path, created_at, updated_at,
version, deleted_at, then the group's extension fields. Times are Unix
epochs."""

_LIST = f"""\
Output: table (default), --format json (array, [] when empty) or csv (header
row always). Oldest first.
{_RECORD_KEYS}"""

_STATUS = """\
Output: a report for people, not a stable format to parse. Use the exit code."""

_WRITE_SENTINEL = """\
Output: a report for people, not a stable format to parse. With --write the
last stdout line is SUCCESS when it worked."""

OUTPUT_HELP: dict[str, str] = {
    "add": "Output: the new record id, on one line.",
    "get": f"""\
Output: table (default), --format json (a one-element array) or csv (header
and one row). A record that is not found prints nothing on stdout and exits 1.
{_RECORD_KEYS}""",
    "list": _LIST,
    "query": _LIST,
    "search": """\
Output: a JSON array of records (default) or csv with a header row. Keys are
the record columns (as `pdata get`) plus every searched group's extension
fields, or with --select: id, record_group and the named fields. --count-only
prints a number (json), or a `count` header and value (csv).""",
    "update": """\
Output: "updated record <id> (version <n>)". On a version conflict, exit 3 and
a diff; --format affects only that diff.""",
    "delete": """\
Output: "deleted record <id>". On a version conflict, exit 3 and a diff.""",
    "restore": 'Output: "restored record <id>".',
    "schema add-field": """\
Output: "added field '<name>' (<TYPE>) to '<group>'".""",
    "schema list": """\
Output: one line per group (default), or --format json or csv with
record_group, row_count, max_updated_at (epoch; when never, null in json and
empty in csv) and has_extension_table.""",
    "schema show": """\
Output: one line per column (default), or --format json or csv with source,
name, type, description and added_at. A group that does not exist shows the
base columns only.""",
    "readiness-scan": "Output: a markdown report (default), or --format json.",
    "init": f"{_WRITE_SENTINEL} A failed write\nprints an ERROR: line.",
    "reorganize": f"{_WRITE_SENTINEL} A failed write\nprints an ERROR: line.",
    "rename-group": _WRITE_SENTINEL,
    "migration-notice": "Output: the migration banner, or nothing. Always exits 0.",
    "reconcile-session-output": _STATUS,
    "migrate-uuid": _STATUS,
    "verify": _STATUS,
    "dump": _STATUS,
    "rehydrate": _STATUS,
    "resolve": _STATUS,
    "sync-check": _STATUS,
}


class _OutputHelpFormatter(argparse.HelpFormatter):
    """Keeps multi-line text (the epilogs) as written and wraps single-line descriptions, which
    RawDescriptionHelpFormatter would print as one very long line."""

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        if "\n" in text:
            return "".join(indent + line for line in text.splitlines(keepends=True))
        return super()._fill_text(text, width, indent)


def add_output_help(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser], prefix: str = "",
) -> None:
    """Append each verb's `Output:` section to the end of its --help, including subverbs. A verb
    with no entry in OUTPUT_HELP raises KeyError, so a new verb cannot ship without one."""
    for name, parser in subparsers.choices.items():
        nested = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if nested:
            add_output_help(nested[0], f"{prefix}{name} ")
            continue
        parts = (parser.epilog, OUTPUT_HELP[f"{prefix}{name}"])
        # The trailing newline marks one-line sections as verbatim too.
        parser.epilog = "\n\n".join(part for part in parts if part) + "\n"
        parser.formatter_class = _OutputHelpFormatter
