# Design

## Context

pdata has no required fields or allowed values; the standard here is instruction only. Field names
follow those already in use (`ws_id`, `deadline_at`, `hardness`, `state`), so existing records need no
conversion. `ccst pdata update` is version-checked and exits 3 on a conflict.

## Goals / Non-Goals

**Goals:** one definition of the two record types; status kept current by close-out and mirroring.

**Non-Goals:** validation in code, action and link records, creating record groups automatically,
converting existing data.

## Decisions

- The reference lives at `pm-project-layout-reference/references/records.md`: no new skill, so no new
  description loaded into every session.
- The update step runs automatically at the end of a mirroring run and at close-out, and writes only
  after the user approves its table, like other judgement-based writes. Silent writes were rejected:
  a wrong status is worse than a stale one, and the record says who last verified it.
- A project with no `workstream-status` rows keeps using its index or status files. The step never
  creates the group or registers fields by itself.
- A deadline without `kind` is an ordinary deadline, so existing rows stay valid.

## Risks / Trade-offs

- [Instruction only, a session may skip it] -> validation arrives in a later change; marker-phrase
  tests keep the wording in place.
- [Two sessions update one record] -> the version read for the approval table is used, so the second
  write is rejected and the user is asked again.
- [Two sessions add the same ws_id] -> not prevented until validation exists; the step queries first.
