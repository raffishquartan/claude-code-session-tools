# Design

## Context

`pm due` already reads every project's store read-only.

## Goals / Non-Goals

**Goals:** one screen across projects. **Non-Goals:** a web page; editing.

## Decisions

- Reuse the due counts, so the two commands cannot disagree.
- Show projects that have not adopted too, and say so.

## Risks / Trade-offs

- [A long list in a large setup] -> closed workstreams and empty projects are left out.
