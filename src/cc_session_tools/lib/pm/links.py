"""Tags from records and files to workstreams, and the view of everything on one workstream."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from cc_session_tools.lib.pdata import ids, init_paths, repository, service
from cc_session_tools.lib.pm import standard


def _link_id(project: str, ws_id: str, target: str) -> str:
    """The same on every machine, so two sessions cannot record one link twice."""
    return ids.deterministic_record_id(project, f"{standard.LINKS}:{ws_id.lower()}:{target}")


def link(project: str, ws_id: str, target: str) -> str:
    """Tag a record id or project-relative path with a workstream. Safe to repeat."""
    if not standard.is_adopted(project):
        raise standard.StandardError(f"{project} has not adopted the standard: run `ccst pm adopt`")
    if ids.is_record_id(target):
        if service.get_record(project=project, record_id=target) is None:
            raise standard.StandardError(f"no record {target} in {project}")
    elif PurePosixPath(target).is_absolute() or ".." in PurePosixPath(target).parts:
        raise standard.StandardError(f"a file target must be project-relative: {target!r}")
    record_id = _link_id(project, ws_id, target)
    existing = service.get_record(project=project, record_id=record_id, include_deleted=True)
    if existing is None:
        service.add_record(
            project=project, record_group=standard.LINKS, content=f"{ws_id} {target}",
            file_path=None, fields={"workstream_id": ws_id, "target": target}, record_id=record_id,
        )
    elif existing.deleted_at is not None:
        service.restore_record(project=project, record_id=record_id)
    return record_id


def unlink(project: str, ws_id: str, target: str) -> None:
    existing = service.get_record(project=project, record_id=_link_id(project, ws_id, target))
    if existing is None:
        raise standard.StandardError(f"{target} is not linked to {ws_id}")
    service.delete_record(project=project, record_id=existing.id, expected_version=existing.version)


@dataclass(frozen=True, slots=True)
class View:
    workstream: dict[str, str]
    deadlines: list[dict[str, str]]
    actions: list[dict[str, str]]
    links: list[dict[str, str]]
    files: list[str]


def _files_under(project: str, folder: str) -> list[str]:
    root = init_paths.default_projects_root() / project
    base = root / folder
    if not folder or ".." in Path(folder).parts or Path(folder).is_absolute() or not base.is_dir():
        return []
    return sorted(p.relative_to(root).as_posix() for p in base.rglob("*") if p.is_file())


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
                and row.get("state") not in standard.GROUPS[group].ended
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
        ("Files in folder", found.files),
    )
    for heading, items in sections:
        if items:
            lines.append(f"{heading}:")
            lines.extend(f"  {' '.join(item.split())}" for item in items)
    return "\n".join(lines)
