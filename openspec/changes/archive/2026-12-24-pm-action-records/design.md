# Design

## Context

Adoption and record checks exist. `TaskCreate` payloads carry `subject`.

## Goals / Non-Goals

**Goals:** make action records the path of least effort. **Non-Goals:** blocking TaskUpdate;
moving existing tasks; editing any CLAUDE.md.

## Decisions

- Actions have no date: a dated item is a deadline, so there is one list of dates.
- Deny with a filled-in command, rather than warn, because a warning leaves the task created.
- Fail open: a broken store must not stop a session tracking work.

## Risks / Trade-offs

- [A session outside the project folder is not caught] -> the project's CLAUDE.md says the same.
