"""``ccst upgrade``: everything that an upgrade from 6.x needs, in the one order that is safe. Each step looks at what is there, so the
command can be run again at any time and goes on where something is left.

The user's files come after the records and only when no older ``ccst`` is on the PATH: an older one takes ``project:<name>`` for the
name of a new project."""
from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable

from cc_session_tools import __version__
from cc_session_tools.lib import (
    instruction_files, job_names, names_check, names_migration, names_rewrite, phone_setup, tasklist, terminal,
)
from cc_session_tools.lib.scheduler.registry import RegistryError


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
    for job_id in job_names.resume_stopped(names_migration.COMMAND):
        print(f"The job {job_id} was suspended because the records waited. It is on again.")
    return []


def _asked_alone(plan: names_rewrite.Plan) -> tuple[list[names_rewrite.FileChange], list[str]]:
    """Ask about each file that no command changes unasked: the global CLAUDE.md, what it imports, and copies of them. Returns those to
    change and what is left to do."""
    accepted, left = [], []
    for change in plan.changes:
        if not change.by_hand:
            continue
        print(f"Your global CLAUDE.md, a file that it imports, or a copy of one:\n{names_rewrite.show_lines(change)}")
        if terminal.yes("Change this file as shown? A copy is kept."):
            accepted.append(dataclasses.replace(change, by_hand=False))
        else:
            left.append(f"change by hand, as shown above: {change.path}")
    return accepted, left


def _texts(*, dry_run: bool, write: bool) -> list[str]:
    """The names in the user's files. Returns what is left to do."""
    plan = names_rewrite.plan(instruction_files.defaults())
    alone = not (dry_run or write) and terminal.can_ask() and names_migration.texts_problem() is None
    asked = [change for change in plan.changes if change.by_hand] if alone else []
    if shown := names_rewrite.show(dataclasses.replace(plan, changes=[change for change in plan.changes if change not in asked])):
        print(shown)
    left = _write_texts(plan, dry_run=dry_run, write=write, asked=bool(asked))
    if asked:
        accepted, declined = _asked_alone(plan)
        left += declined
        if accepted:
            left += _written(names_rewrite.Plan(accepted), "the files that you said yes to still have names without project: or repo:")
    return left


def _written(plan: names_rewrite.Plan, later: str) -> list[str]:
    """Change the files of *plan*. Returns what is left to do, *later* when nothing could be changed."""
    try:
        result = names_rewrite.write(plan)
    except names_rewrite.Problem as exc:
        print(f"Your files were not changed: {exc}")
        return [later]
    for path in result.done:
        print(f"changed: {path}")
    if result.done:
        print(f"To take it back: ccst names rewrite --undo {result.time}")
    return [f"{path} was not changed: it {problem}" for path, problem in result.failed]


def _write_texts(plan: names_rewrite.Plan, *, dry_run: bool, write: bool, asked: bool) -> list[str]:
    """The files that are changed together. *asked*: the others get a question of their own."""
    files = sum(1 for change in plan.changes if not change.by_hand)
    by_hand = [] if asked else [f"change by hand, as shown above: {change.path}" for change in plan.changes if change.by_hand]
    if by_hand and not dry_run:
        by_hand.append(f"or run {names_migration.COMMAND} in a terminal, which asks about each of these files")
    by_hand += [f"look at line {item.line} of {item.path}, listed above" for item in plan.listed if item.certain]
    if maybe := sum(1 for item in plan.listed if item.known and not item.certain):
        print(f"{maybe} name(s) listed above are perhaps in no command. Correct those that are.\n")
    if not files:
        print("No file to change." if not (by_hand or asked) else "No other file to change.")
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
    which = "this file" if files == 1 else f"these {files} files"
    if not write and not (terminal.can_ask() and terminal.yes(f"Change {which} as shown? A copy of each is kept.")):
        how = f"{names_migration.COMMAND} --write-texts"
        print("Your files were not changed.")
        return [f"{later}. To change them as shown, when the user has seen them and agrees: {how}", *by_hand]
    return [*_written(plan, later), *by_hand]


def _change_jobs(changes: list[job_names.JobChange]) -> None:
    """Ask about each job and change those that the user said yes to."""
    accepted = []
    for change in changes:
        print(change.show())
        if terminal.yes("Change this job as shown?"):
            accepted.append(change)
    if not accepted:
        return
    print(f"Copy of the commands as they were: {job_names.keep_copy(accepted)}")
    for change in accepted:
        try:
            job_names.write(change)
        except RegistryError as exc:
            print(f"The job {change.spec.job_id} was not changed: {exc}")
        else:
            print(f"changed: the job {change.spec.job_id}. To take it back: {change.take_back}")


def _jobs(dry_run: bool) -> list[str]:
    """Scheduled jobs whose command gives a bare name."""
    if changes := job_names.plan(names_rewrite.Names()):
        if dry_run or not terminal.can_ask():
            print("\n".join(change.show() for change in changes))
            print(f"{names_migration.COMMAND} asks about {'this' if len(changes) == 1 else 'each'} in a terminal.")
        elif problem := names_migration.texts_problem():
            print(f"No job was changed: {problem}")
        else:
            _change_jobs(changes)
    report = names_check.Report()
    names_check.job_findings(report, names_rewrite.Names())
    for finding in report.findings:
        print(finding.text)
    if not report.findings:
        print("No job gives a name without project: or repo:.")
    return [finding.text for finding in report.findings if finding.weight is names_check.Weight.BLOCKS]


def _give_shared_lists() -> None:
    """Ask whose each list is that several folders had."""
    for one in tasklist.shared():
        print(f"{' and '.join(map(str, one.owners))} had one task list, {one.place}. Only one can keep it; another begins an empty one.")
        for number, owner in enumerate(one.owners, 1):
            print(f"  {number}  {owner}")
        answer = terminal.ask("Whose is it? Its number, or Enter to decide later: ")
        if answer not in map(str, range(1, len(one.owners) + 1)):
            continue
        try:
            print("\n".join(tasklist.give(one, one.owners[int(answer) - 1])))
        except (tasklist.Problem, OSError) as exc:
            print(f"The task list stays as it is: {exc}")


def _task_lists(ask: bool) -> list[str]:
    """A list that one folder had moves when a session starts there."""
    if ask and not names_migration.waiting():
        _give_shared_lists()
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


def _phone() -> list[str]:
    """Never left to do: nobody needs it."""
    phone_setup.offer()
    return []


def run(*, dry_run: bool, write_texts: bool, doctor: Callable[[], bool]) -> int:
    """*doctor* shows the health check and returns whether something in it failed. Returns 1 while something is left to do."""
    print(f"Upgrade to ccst {__version__}{': dry run, nothing is changed' if dry_run else ''}")
    for path, version in names_migration.installed():
        print(f"{path}: {version}")
    left = []
    ask = not (dry_run or write_texts) and terminal.can_ask()
    steps: list[tuple[str, Callable[[], list[str]]]] = [
        ("Records and messages", lambda: _records(dry_run)),
        ("Names in your instruction files", lambda: _texts(dry_run=dry_run, write=write_texts)),
        ("Scheduled jobs", lambda: _jobs(dry_run or write_texts)),
        ("Task lists", lambda: _task_lists(ask)),
    ]
    if ask and phone_setup.to_offer():
        steps.append(("Approval from your phone (optional)", _phone))
    for title, step in steps:
        _say(title)
        try:
            left += step()
        except (OSError, sqlite3.Error, RegistryError) as exc:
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
