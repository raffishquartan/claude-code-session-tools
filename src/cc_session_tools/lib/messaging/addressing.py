# src/cc_session_tools/lib/messaging/addressing.py
"""Decide whether a message is addressed to a given session context.

Identity is always the session uuid (never the display tag). Project matching
uses the project label. Description-addressed messages are advisory candidates
that any session may claim."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.projects import KINDS, partition


class MatchKind(str, Enum):
    NONE = "none"
    RECIPIENT = "recipient"     # auto-read applies
    CANDIDATE = "candidate"     # description-addressed; propose + claim


def project_labels(project: str, own_partition: str) -> tuple[str, ...]:
    """The recipients of project messages that mean the folder *project* with the partition *own_partition*: its plain name,
    which is what is stored, and the qualified name, which releases before 6.24.0 stored as it was typed."""
    return (project, *(f"{kind}:{project}" for kind in KINDS if own_partition == partition(kind, project)))


@dataclass(frozen=True)
class SessionContext:
    uuid: str
    project: str
    partition: str
    ref: str = ""  # the qualified name that the caller gave, which says the kind when there is no partition

    @property
    def labels(self) -> tuple[str, ...]:
        found = project_labels(self.project, self.partition)
        return (*found, self.ref) if self.ref and self.ref not in found else found


def targets(message: Message, ctx: SessionContext) -> MatchKind:
    if message.status in ("read", "claimed", "archived"):
        return MatchKind.NONE
    if message.to_kind == "session":
        return MatchKind.RECIPIENT if message.to_value == ctx.uuid else MatchKind.NONE
    if message.to_kind == "project":
        return MatchKind.RECIPIENT if message.to_value in ctx.labels else MatchKind.NONE
    return MatchKind.CANDIDATE
