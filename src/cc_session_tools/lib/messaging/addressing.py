# src/cc_session_tools/lib/messaging/addressing.py
"""Decide whether a message is addressed to a given session context.

Identity is always the session uuid (never the display tag). A project or repo is
matched by its qualified name, see ``Address``. Description-addressed messages are advisory candidates
that any session may claim."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType

from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.refs import KINDS, Ref


class MatchKind(str, Enum):
    NONE = "none"
    RECIPIENT = "recipient"     # auto-read applies
    CANDIDATE = "candidate"     # description-addressed; propose + claim


# What a message stores for a project or repo, ``project:<name>`` or ``repo:<name>``; for a folder in no root its partition.
Label = NewType("Label", str)


def label_of(partition: str) -> Label:
    """The label of the folder whose messages wait in *partition*. Also for a folder whose name no :class:`Ref` can have."""
    for kind in KINDS:
        if partition.startswith(f"{kind}s/"):
            return Label(f"{kind}:{partition.removeprefix(f'{kind}s/')}")
    return Label(partition)


@dataclass(frozen=True, slots=True)
class Address:
    """What a message to a project or repo is addressed to, as its sessions look for it."""

    label: Label
    partition: str

    @property
    def bare(self) -> str:
        """The recipient as releases before 7.0.0 stored it. It says no kind, so it counts only in the partition of the folder."""
        return self.partition.split("/", 1)[-1]

    def takes(self, message: Message) -> bool:
        return message.to_value == self.label or (message.to_value == self.bare and message.to_location == self.partition)


@dataclass(frozen=True)
class SessionContext:
    uuid: str
    partition: str
    ref: Ref | None = None  # the caller's own word for the folder, when it gives no partition

    @property
    def address(self) -> Address:
        return Address(Label(str(self.ref)) if self.ref else label_of(self.partition), self.partition)


def targets(message: Message, ctx: SessionContext) -> MatchKind:
    if message.status in ("read", "claimed", "archived"):
        return MatchKind.NONE
    if message.to_kind == "session":
        return MatchKind.RECIPIENT if message.to_value == ctx.uuid else MatchKind.NONE
    if message.to_kind == "project":
        return MatchKind.RECIPIENT if ctx.address.takes(message) else MatchKind.NONE
    return MatchKind.CANDIDATE
