# Design

## Context

Deadlines and actions already carry `workstream_id`; other records and files do not.

## Goals / Non-Goals

**Goals:** many-to-many tags without changing existing groups. **Non-Goals:** required tagging;
checking that a linked file exists (it may be on another machine).

## Decisions

- One record per pair, with a deterministic id, so two machines agree and a repeat is a no-op.
- Folder files are listed from disk, so they need no link.

## Risks / Trade-offs

- [A linked file is renamed] -> the old path still shows; take the tag off and add it again.
