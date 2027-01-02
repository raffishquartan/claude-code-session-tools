"""Where every project stands: open workstreams, their next actions and what is due. Read-only."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from cc_session_tools.lib.pm import due, standard
from cc_session_tools.lib.refs import Ref


@dataclass(frozen=True, slots=True)
class Workstream:
    ws_id: str
    name: str
    state: str
    next_action: str
    next_action_owner: str
    open_actions: int


@dataclass(frozen=True, slots=True)
class ProjectOverview:
    project: Ref
    adopted: bool
    overdue: int
    soon: int
    workstreams: list[Workstream]

    @property
    def empty(self) -> bool:
        return not (self.overdue or self.soon or self.workstreams)


def collect(project: Ref, *, today: date) -> ProjectOverview:
    """Raises due.NoStoreError when the project has no store (never creates one), and ValueError
    for an invalid project name."""
    report = due.collect(project, today=today, days=due.DEFAULT_DAYS)
    conn = standard.readonly(project)
    assert conn is not None  # due.collect raised if there is no store
    try:
        actions = Counter(
            row.get("workstream_id", "").lower()
            for _, row in standard.live_rows(conn, standard.ACTIONS)
            if row.get("state", "").lower() not in standard.GROUPS[standard.ACTIONS].ended
        )
        workstreams = [
            Workstream(
                ws_id=row.get("ws_id", ""), name=row.get("name", ""), state=row.get("state", ""),
                next_action=row.get("next_action", ""),
                next_action_owner=row.get("next_action_owner", ""),
                # a row with no ws_id must not collect the actions that name no workstream
                open_actions=actions[row["ws_id"].lower()] if row.get("ws_id") else 0,
            )
            for _, row in standard.live_rows(conn, standard.WORKSTREAMS)
            if row.get("state", "").lower() not in standard.GROUPS[standard.WORKSTREAMS].ended
        ]
        adopted = standard.adopted(conn, project)
    finally:
        conn.close()
    return ProjectOverview(
        project=project, adopted=adopted, overdue=len(report.overdue), soon=len(report.soon),
        workstreams=sorted(workstreams, key=lambda w: w.ws_id),
    )


def render(found: ProjectOverview) -> str:
    lines = [f"{found.project}: {found.overdue} overdue, {found.soon} due soon"
             + ("" if found.adopted else " (not adopted)")]
    for ws in found.workstreams:
        line = f"  {ws.ws_id or '?'} {ws.name} [{ws.state}]"
        if ws.next_action:
            line += f" - {ws.next_action}"
        if ws.next_action_owner:
            line += f" ({ws.next_action_owner})"
        if ws.open_actions:
            line += f", {ws.open_actions} open action(s)"
        lines.append("  " + " ".join(line.split()))  # one line per workstream, whatever the text holds
    return "\n".join(lines)
