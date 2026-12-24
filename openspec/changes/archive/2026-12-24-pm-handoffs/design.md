# Design

## Context

Orchestration already writes a prompt file per spin-off and waits for a report.

## Goals / Non-Goals

**Goals:** see what is out and unanswered. **Non-Goals:** sending messages; replacing handover notes.

## Decisions

- Fields are `sender` and `recipient`: `from` and `to` are SQL words.
- The note is the record's existing `file_path`, not a second field.

## Risks / Trade-offs

- [A session forgets to update the state] -> the next orchestration lists it as open.
