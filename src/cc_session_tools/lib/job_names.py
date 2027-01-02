"""Puts ``project:`` or ``repo:`` before the bare names in the commands of scheduled jobs, where the meaning is certain."""
from __future__ import annotations

import json
import shlex
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from cc_session_tools.lib import name_texts, projects
from cc_session_tools.lib.names_rewrite import BACKUPS, Names
from cc_session_tools.lib.paths import data_home
from cc_session_tools.lib.scheduler import ledger, registry, state, store
from cc_session_tools.lib.scheduler.jobspec import JobSpec


@dataclass(frozen=True, slots=True)
class JobChange:
    spec: JobSpec  # as it was read
    command: tuple[str, ...]

    def show(self) -> str:
        return f"The job {self.spec.job_id}:\n    - {shlex.join(self.spec.command)}\n    + {shlex.join(self.command)}"

    @property
    def take_back(self) -> str:
        return f"ccsched edit {self.spec.job_id} --command {shlex.join(self.spec.command)}"


def _meant(use: name_texts.Use, names: Names, stored: Sequence[projects.Ref]) -> projects.Ref | None:
    answer = names.decide(use)
    if isinstance(answer, projects.Ref):
        return answer
    # Records without a folder are used by their name alone, so a command meant them.
    only_records = not (use.problem or use.dynamic or names.unseen or names.refs(use.name))
    return next((ref for ref in stored if ref.kind == "project" and ref.name == use.name), None) if only_records else None


def plan(names: Names) -> list[JobChange]:
    """Raises registry.RegistryError or OSError."""
    if not store.db_path().exists():
        return []
    stored = [place.ref for place in projects.places() if place.has_store]
    found = []
    for spec in registry.load_registry():
        text = name_texts.BETWEEN_WORDS.join(spec.command)
        uses, _ = name_texts.uses_in_command(spec.command)
        meant = {use.at: ref for use in uses if (ref := _meant(use, names, stored)) is not None}
        for at in sorted(meant, reverse=True):
            text = f"{text[:at]}{meant[at].kind}:{text[at:]}"
        if meant:
            found.append(JobChange(spec, tuple(text.split(name_texts.BETWEEN_WORDS))))
    return found


def keep_copy(changes: Sequence[JobChange]) -> Path:
    """Save the commands as they are. Raises OSError."""
    folder = data_home() / BACKUPS
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    copy = folder / f"jobs-{datetime.now().strftime('%Y.%m.%d-%H%M%S-%f')}.json"
    with copy.open("x", encoding="utf-8") as file:
        json.dump({change.spec.job_id: list(change.spec.command) for change in changes}, file, indent=2)
    return copy


def write(change: JobChange) -> None:
    """Raises registry.RegistryError, also when the job was edited since it was read."""
    registry.replace_job(replace(change.spec, command=change.command))


def resume_stopped(reason: str) -> list[str]:
    """Turn on again the jobs that were suspended because their last runs failed with *reason* in their text. Returns the ids of those
    that run again: one that the user disabled stays off."""
    if not store.db_path().exists():
        return []
    enabled = {spec.job_id for spec in registry.load_registry() if spec.enabled}
    found = []
    for job_id, known in state.load_all_state().items():
        if known.suspended:
            failed = [entry for entry in ledger.read_recent(job_id) if entry["event"] == ledger.LedgerEvent.FAIL.value]
            if failed and reason in str(failed[-1]["error"]) and state.clear_suspended(job_id) and job_id in enabled:
                found.append(job_id)
    return found
