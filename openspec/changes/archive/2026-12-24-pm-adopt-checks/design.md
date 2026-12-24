# Design

## Context

All writes go through `service.add_record` and `update_record`; imports, resolve and rehydrate do not.

## Goals / Non-Goals

**Goals:** reject bad writes where a project asks for it. **Non-Goals:** checking imports or merges;
action and hand-off groups (later changes).

## Decisions

- Adoption is a record with a deterministic id in `pm-adoption`, so it syncs like any data.
- Checks run inside the write transaction, so two sessions cannot take one `ws_id`.
- A record in an ended state is only checked for allowed values, so old ones can be closed.
- An update is checked on the merged record, so an old open record must be completed when changed.

## Risks / Trade-offs

- [Invalid records arrive by import or merge] -> `pm status` and the doctor check list them.
- [An older ccst on another machine does not check] -> same.
