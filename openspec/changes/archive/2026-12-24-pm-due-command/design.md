# Design

## Context

Records follow `pm-project-layout-reference/references/records.md`, which the store does not enforce,
so reading must tolerate missing and free-text values.

## Goals / Non-Goals

**Goals:** see due items without asking. **Non-Goals:** any write; validation; project overview.

## Decisions

- Stores are opened read-only, so looking never creates one.
- A date is the first 10 characters of `deadline_at`; anything else counts as undated.
- Only state `open` is listed; open-ended rows with no state are counted, not listed.
- "Stale": a workstream not closed or dormant whose `last_verified_at` is over 14 days old or absent.
- The hook reads the project from the working directory under `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`,
  says nothing when there is nothing to report, and on any error says nothing and logs telemetry.

## Risks / Trade-offs

- [Adds lines to every session in projects with old rows] -> counts plus the five nearest only.
