# Handover note

The note is written last, after report-backs are processed and deadlines reconciled. It lives at
`cc-sessions/<tag>/out/handover.md` of the orchestration session (or the profile's handover
location), so the next orchestration finds it from the session folder.

Fixed structure, one section each:

1. Gap and period covered: previous orchestration tag and date, this session's date, gap in days.
2. Decisions taken: number, choice, reason.
3. Decisions still open: number, options, who must answer.
4. Actions dispatched: spin-off file, status, whether the report-back arrived.
5. Awaiting replies: from whom, since when, the deadline id.
6. Deadlines changed: added, closed, moved, with ids.
7. Workstreams: each touched workstream's state and next step, and every hand-off record not yet closed.
8. Next orchestration: suggested date and what it must read first.

Deadlines are reconciled before the note is written, so section 6 matches the data. The note names
every outstanding item; the next orchestration carries each into its first report.
