"""Tags from records and files to workstreams, and the view of everything on one workstream."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import PurePosixPath

from cc_session_tools.lib.pdata import ids, repository, service
from cc_session_tools.lib.pm import standard
from cc_session_tools.lib.pdata.store import project_root
from cc_session_tools.lib.projects import project_arg


def _link_id(project: str, ws_id: str, target: str) -> str:
    """The same on every machine, so two sessions cannot record one link twice."""
    return ids.deterministic_record_id(project, f"{standard.LINKS}:{ws_id.lower()}:{target}")


def _normalised(target: str) -> str:
    """One spelling per target, so `./a.md` and `a.md` are one link."""
    text = target.strip()
    if ids.is_record_id(text.lower()):
        return text.lower()
    path = PurePosixPath(text)
    if not path.parts or path.is_absolute() or ".." in path.parts:
        raise standard.StandardError(f"a file target must be project-relative: {target!r}")
    return path.as_posix()


def _require_links(project: str) -> None:
    """Checked before any store is opened for writing, which would create a missing one."""
    if not standard.is_adopted(project) or not standard.fields_registered(project, standard.LINKS):
        raise standard.StandardError(
            f"{project} cannot take links yet: run `ccst pm adopt --project {project_arg(project)} --write`"
        )


def link(project: str, ws_id: str, target: str) -> str:
    """Tag a record id or project-relative path with a workstream. Safe to repeat."""
    _require_links(project)
    target = _normalised(target)
    if ids.is_record_id(target) and service.get_record(project=project, record_id=target) is None:
        raise standard.StandardError(f"no record {target} in {project}")
    if not standard.has_workstream(project, ws_id):
        raise standard.StandardError(f"no workstream {ws_id} in {project}")
    fields = {"workstream_id": ws_id, "target": target}
    record_id = _link_id(project, ws_id, target)
    existing = service.get_record(project=project, record_id=record_id, include_deleted=True)
    if existing is None:
        service.add_record(
            project=project, record_group=standard.LINKS, content=f"{ws_id} {target}",
            file_path=None, fields=fields, record_id=record_id,
        )
        return record_id
    if existing.deleted_at is not None:
        service.restore_record(project=project, record_id=record_id)
    record = service.get_record(project=project, record_id=record_id)
    assert record is not None
    if (str(record.fields["workstream_id"]).lower(), record.fields["target"]) != (ws_id.lower(), target):
        service.update_record(
            project=project, record_id=record_id, expected_version=record.version,
            content=None, file_path=None, fields=fields,
        )
    return record_id


def unlink(project: str, ws_id: str, target: str) -> None:
    """Take the tag off, including one added by hand with `ccst pdata add`."""
    _require_links(project)
    target = _normalised(target)
    matches = [
        record for record in service.list_records(project=project, record_group=standard.LINKS)
        if str(record.fields.get("workstream_id", "")).lower() == ws_id.lower()
        and record.fields.get("target") == target
    ]
    if not matches:
        raise standard.StandardError(f"{target} is not linked to {ws_id}")
    for record in matches:
        try:
            service.delete_record(project=project, record_id=record.id, expected_version=record.version)
        except service.VersionConflictError as exc:
            raise standard.StandardError(f"another session changed {record.id}: try again") from exc


@dataclass(frozen=True, slots=True)
class View:
    workstream: dict[str, str]
    deadlines: list[dict[str, str]]
    actions: list[dict[str, str]]
    links: list[dict[str, str]]
    handoffs: list[dict[str, str]]
    files: list[str]


def _files_under(project: str, folder: str) -> list[str]:
    """Only a folder below workstreams/ or workstreams-archived/ that resolves inside the project
    is listed, so a bad `folder` value or a symlink cannot list anything else."""
    parts = PurePosixPath(folder).parts
    if len(parts) < 2 or parts[0] not in ("workstreams", "workstreams-archived") or ".." in parts:
        return []
    root = project_root(project).resolve()
    base = root.joinpath(*parts)
    if not os.path.isdir(base) or not base.resolve().is_relative_to(root):
        return []
    return sorted(
        p.relative_to(root).as_posix() for p in base.rglob("*")
        if p.is_file() and p.resolve().is_relative_to(root)
    )


def view(project: str, ws_id: str) -> View:
    """Everything on one workstream. Read-only. Raises StandardError for an unknown ws_id."""
    conn = standard.readonly(project)
    if conn is None:
        raise standard.StandardError(f"{project} has no data store")
    try:
        def mine(group: str) -> list[dict[str, str]]:
            return [
                row for _, row in standard.live_rows(conn, group)
                if row.get("workstream_id", "").lower() == ws_id.lower()
                and row.get("state", "").lower() not in standard.GROUPS[group].ended
            ]

        workstream = next(
            (row for _, row in standard.live_rows(conn, standard.WORKSTREAMS)
             if row.get("ws_id", "").lower() == ws_id.lower()),
            None,
        )
        if workstream is None:
            raise standard.StandardError(f"no workstream {ws_id} in {project}")
        linked = []
        for row in mine(standard.LINKS):
            target = row.get("target", "")
            label = target
            if ids.is_record_id(target):
                record = repository.get_base_record(conn, target)
                label = (
                    "(deleted record)" if record is None or record["deleted_at"] is not None
                    else f"{record['record_group']}: {' '.join(record['content'].split())[:100]}"
                )
            linked.append({"target": target, "label": label})
        return View(
            workstream=workstream,
            deadlines=sorted(mine(standard.DEADLINES), key=lambda r: r.get("deadline_at", "")),
            actions=mine(standard.ACTIONS),
            links=linked,
            handoffs=mine(standard.HANDOFFS),
            files=_files_under(project, workstream.get("folder", "")),
        )
    finally:
        conn.close()


def render(found: View) -> str:
    ws = found.workstream
    lines = [f"{ws.get('ws_id')} {ws.get('name', '')} [{ws.get('state', '')}]"]
    lines.extend(
        f"{name}: {' '.join(ws[name].split())}"
        for name in ("summary", "next_action", "next_action_owner", "last_verified_at") if ws.get(name)
    )
    sections = (
        ("Open deadlines", [f"{r.get('deadline_at', '')} {r.get('title', '')}" for r in found.deadlines]),
        ("Open actions", [f"{r.get('title', '')} ({r.get('owner', '')})" for r in found.actions]),
        ("Linked", [item["label"] for item in found.links]),
        ("Hand-offs", [
            f"{r.get('sender', '')} -> {r.get('recipient', '')} [{r.get('state', '')}] {r.get('file_path', '')}"
            for r in found.handoffs
        ]),
        ("Files in folder", found.files),
    )
    for heading, items in sections:
        if items:
            lines.append(f"{heading}:")
            lines.extend(f"  {' '.join(item.split())}" for item in items)
    return "\n".join(lines)
