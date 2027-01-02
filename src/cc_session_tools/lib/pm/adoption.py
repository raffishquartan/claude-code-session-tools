"""Switching a project over to the record standard, and back."""
from __future__ import annotations

from cc_session_tools.lib.pdata import service
from cc_session_tools.lib.pm import standard
from cc_session_tools.lib.refs import Ref

PROJECT_GUIDANCE = """\
## Actions are records, not tasks

In this project never use TaskCreate. Keep every action as a record: `ccst pdata add --group actions`
with title, state=open, owner and workstream_id. Anything with a date is a `deadlines` record
instead. End an action by setting state to done or dropped. See pm-project-layout-reference,
references/records.md.
"""


def adopt(project: Ref) -> None:
    """Register the standard's fields and write the adoption record. Safe to repeat."""
    for group, spec in standard.GROUPS.items():
        present = {column["name"] for column in service.schema_show(project=project, record_group=group)}
        for name in spec.fields:
            if name not in present:
                service.schema_add_field(
                    project=project, record_group=group, field_name=name,
                    sql_type="INTEGER" if name in spec.integers else "TEXT",
                    description=None, default=None,
                )
    record_id = standard.adoption_id(project)
    existing = service.get_record(project=project, record_id=record_id, include_deleted=True)
    if existing is None:
        service.add_record(
            project=project, record_group=standard.ADOPTION_GROUP,
            content="This project follows the project record standard.",
            file_path=None, fields={}, record_id=record_id,
        )
    elif existing.deleted_at is not None:
        service.restore_record(project=project, record_id=record_id)


def unadopt(project: Ref) -> None:
    existing = service.get_record(project=project, record_id=standard.adoption_id(project))
    if existing is not None:
        service.delete_record(project=project, record_id=existing.id, expected_version=existing.version)
