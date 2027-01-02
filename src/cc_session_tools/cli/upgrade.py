"""``ccst upgrade``: everything that an upgrade from 6.x needs, in the one order that is safe. Each step looks at what is there, so the
command can be run again at any time and goes on where something is left.

The user's files come after the records and only when no older ``ccst`` is on the PATH: an older one takes ``project:<name>`` for the
name of a new project."""
from __future__ import annotations

import sqlite3
import sys
from collections.abc import Callable

from cc_session_tools import __version__
from cc_session_tools.lib import instruction_files, names_check, names_migration, names_rewrite, tasklist


def _say(title: str) -> None:
    print(f"\n== {title}")


def _records(dry_run: bool) -> list[str]:
    """Returns what is left to do."""
    if dry_run:
        report = names_migration.check()
        for weight in names_check.Weight:
            for finding in report.findings:
                if finding.weight is weight:
                    print(f"{weight.value}: {finding.text}")
        return [finding.text for finding in report.findings if finding.weight is names_check.Weight.BLOCKS]
    try:
        result = names_migration.migrate()
    except names_migration.Refused as exc:
        print("The records were not all moved." if exc.started else "The records were not moved, and nothing was changed.")
        return exc.reasons
    for line in [*names_migration.lines(result), *(f"Note: {note}" for note in result.notes)]:
        print(line)
    return []


def _accepted(files: int) -> bool:
    try:
        answer = input(f"Change {'this file' if files == 1 else f'these {files} files'} as shown? A copy of each is kept. [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _texts(*, dry_run: bool, write: bool) -> list[str]:
    """The names in the user's files. Returns what is left to do."""
    plan = names_rewrite.plan(instruction_files.defaults())
    if shown := names_rewrite.show(plan):
        print(shown)
    files = sum(1 for change in plan.changes if not change.by_hand)
    by_hand = [f"change by hand, as shown above: {change.path}" for change in plan.changes if change.by_hand]
    by_hand += [f"look at line {item.line} of {item.path}, listed above" for item in plan.listed if item.certain]
    if maybe := sum(1 for item in plan.listed if item.known and not item.certain):
        print(f"{maybe} name(s) listed above are perhaps in no command. Correct those that are.\n")
    if not files:
        print("No file to change." if not by_hand else "No other file to change.")
        return by_hand
    later = f"{files} file(s) of yours still give names without project: or repo:, which ccst refuses now"
    if dry_run:
        if problem := names_migration.programs_problem():
            print(f"Your files cannot be changed yet: {problem}")
            return [later, *by_hand]
        return [f"{files} file(s) would be changed", *by_hand]
    if problem := names_migration.texts_problem():
        print(f"Your files were not changed: {problem}")
        return [later, *by_hand]
    terminal = sys.stdin.isatty() and sys.stdout.isatty()
    if not write and not (terminal and _accepted(files)):
        how = f"{names_migration.COMMAND} --write-texts"
        print("Your files were not changed.")
        return [f"{later}. To change them as shown, when the user has seen them and agrees: {how}", *by_hand]
    try:
        result = names_rewrite.write(plan)
    except names_rewrite.Problem as exc:
        print(f"Your files were not changed: {exc}")
        return [later, *by_hand]
    for path in result.done:
        print(f"changed: {path}")
    if result.done:
        print(f"To take it back: ccst names rewrite --undo {result.time}")
    return [*(f"{path} was not changed: it {problem}" for path, problem in result.failed), *by_hand]


def _jobs() -> list[str]:
    """Scheduled jobs whose command gives a bare name."""
    report = names_check.Report()
    names_check.job_findings(report, names_rewrite.Names())
    for finding in report.findings:
        print(finding.text)
    if not report.findings:
        print("No job gives a name without project: or repo:.")
    return [finding.text for finding in report.findings if finding.weight is names_check.Weight.BLOCKS]


def _task_lists() -> list[str]:
    """Only tells: a list moves when a session starts in its folder."""
    found = tasklist.overview()
    if found.moving:
        print(
            f"{len(found.moving)} task list(s) of Claude Code get a name with the kind at the next ccd or ccr in their folder, when no session is open "
            f"there. A copy is kept. They are of {', '.join(map(str, found.moving))}."
        )
    for text in found.decide:
        print(text)
    if not (found.moving or found.decide):
        print("No task list has a name of 6.x.")
    return found.decide


def run(*, dry_run: bool, write_texts: bool, doctor: Callable[[], bool]) -> int:
    """*doctor* shows the health check and returns whether something in it failed. Returns 1 while something is left to do."""
    print(f"Upgrade to ccst {__version__}{': dry run, nothing is changed' if dry_run else ''}")
    for path, version in names_migration.installed():
        print(f"{path}: {version}")
    left = []
    steps: list[tuple[str, Callable[[], list[str]]]] = [
        ("Records and messages", lambda: _records(dry_run)),
        ("Names in your instruction files", lambda: _texts(dry_run=dry_run, write=write_texts)),
        ("Scheduled jobs", _jobs),
        ("Task lists", _task_lists),
    ]
    for title, step in steps:
        _say(title)
        try:
            left += step()
        except (OSError, sqlite3.Error) as exc:
            print(f"This step stopped: {exc}")
            left.append(f"{title}: {exc}")
    _say("Health check")
    if doctor():
        left.append("the health check has a FAIL, see above")
    _say("Left to do")
    for text in left:
        print(f"- {text}")
    if not left:
        print("Nothing.")
    elif not dry_run:
        print(f"Then run {names_migration.COMMAND} again. It goes on where it stopped.")
    return 1 if left else 0
