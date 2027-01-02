# Spin-off prompts, agents and report-backs

## Agent folders

Every dispatched agent gets a working folder `<session dir>/agents/<session-tag>--<task-slug>/`
(short kebab-case slug). Write the exact prompt to `prompt.md` there before dispatching. The agent
keeps an append-only `WORKLOG.md` and writes deliverables into the same folder, and replies with a
summary that points at files. Prompts start `<session-tag>: ` so a transcript identifies its origin.
Choose the model with `select-agent-model`.

## One prompt file per action

Write each action's prompt as its own file under the session's `out/spin-offs/`, named
`<nn>-<slug>.md`, beginning with the shared common block (`_common.md` in the same folder, written
once) and then the action text. The common block holds:

- the project and the orchestration session's tag (the report-back address);
- the profile's standing rules, repeated in full;
- the date and the "since" date of this period;
- the report-back and deadline-registration duties below.

## Required report-back

Each spin-off ends by sending, with `ccmsg send --to-session <orchestration session tag> --subject
"<action slug>: report" --body-file <report file>`, a report that says what was done, what is
waiting on whom, and the ids of every deadline it registered. The tag is written into the file
because `ccmsg` resolves a recipient by name or prefix, and a spun-off session has no other way to
know it. Check the options with `ccmsg send --help`.

## Deadline registration

Every awaited reply and every future action a spin-off creates is registered as a deadline in the
project's pdata deadlines group before the spin-off reports. If the project has no such group, say so in
the report instead of inventing one. Deadlines are closed, never deleted.
Fields follow `pm-project-layout-reference/references/records.md`: an awaited reply is a follow-up, with who is awaited.

## Hand-off records

Where the project has adopted the record standard (`ccst pm status --project project:<project>`), record each
spin-off when its prompt file is written:

```sh
ccst pdata add --project project:<project> --group handoffs --content "<action slug>" --file <prompt file> \
  --field sender=<this session tag> --field recipient=<action slug> --field state=open \
  --field workstream_id=<ws_id>
```

If the add says group `handoffs` does not exist, the project was adopted by an earlier version: run
`ccst pm adopt --project project:<project> --write` once. `--file` is relative to the project. Set `state=reported-back` when its report arrives and
`state=closed` once the report is processed. The next orchestration lists every hand-off not closed
(`ccst pdata query --project project:<project> --group handoffs --where 'state != closed'`). Elsewhere, the handover note is the record.

## Processing report-backs

As each report arrives: check it against the action's intent, update the workstream's state and the hand-off record, mark the
`ccmsg` message dealt with (`ccmsg claim <id> --uuid <uuid> --session <name>`, shown filled in by the list at session start; an unclaimed message is listed again at every session start), and carry anything outstanding into the handover note.
