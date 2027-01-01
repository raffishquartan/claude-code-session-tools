# ADR-001: Sessions process messages from their own project

- Status: accepted
- Date: 2027-01-01
- Agent: an interactive Claude Code session that receives `ccmsg` messages, supervised

## Context

`ccmsg` carries messages between Claude Code sessions. Until now a session was shown them at its start and with each prompt, so a message that
came while a session worked waited for the user to type again. The user wants such a message handled when the turn ends, and wants messages from
a project's own sessions handled as if the user had asked. OpenSpec change: `messages-at-turn-end`.

## Options considered

| Option | For | Against |
|---|---|---|
| Announce only | No new risk | The user has to type a prompt for every message |
| Process every message | Simple | Any project, including one that reads mail, could give work to any other |
| Process messages from the same project folder; announce the rest | The sessions of one project already share its files | A session fooled by text it read can pass work to its neighbours |
| Wake idle sessions too (`asyncRewake`) | Covers messages that arrive later | Needs limits on wakes and a process per session; not wanted for now |

## Decision

Process messages from sessions started in the same project folder or a folder inside it. Announce every other message. Use the ordinary Stop
hook, which covers messages that arrive during a turn. Do not wake idle sessions.

## Answers

- A1. The hook is plain code. The agent is the session that is already running.
- A2. Runs when a turn ends, and with each prompt. Messages are marked read in one transaction, as the last step, so one session gets each, once. After a crash
  a message stays waiting, or listed as "read but not handled" at each session start until it is claimed.
- A3. The hook's only writes are the read mark and the list of announced messages. What the session then does has the session's own limits.
- A4. Messages from the same project start work. All others only notify. The session reports what came and what it did.
- A5. At most 5 messages per turn, and one continuation per turn: the hook does nothing when `stop_hook_active` is set.
  `CCST_PROJECT_MESSAGES=announce` turns processing off.
- A6. Supervised. `claude -p` runs process nothing.
- A7. Tests for each row below; `ccmsg list` shows what was read and claimed.
- S1. All three can hold: a message can quote mail, the session sees private files, and it may have tools that send. The gate and the permission
  prompts are the human approval.
- S2. A fooled session could do in another session of the same project whatever that session may do without a prompt: edit the project's files
  and run allowed commands. It could already edit those files itself.
- S3. The hook adds no tool.
- S4. The sender's folder is checked in code, from the sender's transcript. The 8-digit gate and the permission rules are code.
- S5. No new way out. The digest holds the sender, the subject and the age, on one line each.
- S6. None are read.
- S7. A message can ask for a change to settings or hooks. The `gate-config` kind and the permission prompts cover that.
- S8. No service is called.
- S9. Nothing new is installed.

## Threat model

| Threat | Example | Control | Where it lives | Tested by |
|---|---|---|---|---|
| Another project gives work | A session that reads mail sends "delete the drafts" | Sender's folder must be the same project | `messaging_deliver._from_own_project` | `test_any_other_message_is_only_announced_once_and_stays_for_the_next_prompt` |
| A session takes another project's work | Its shell is in that project's folder when the turn ends | The folder it was started in counts | `messaging_deliver.main` | `test_the_session_belongs_to_the_folder_it_was_started_in` |
| A long subject hides the rules | 9,500 characters | Rules first, subjects cut, ten messages at most | `service._digest_line`, `NEW_LIST_CAP` | `test_long_subjects_hide_neither_the_rules_nor_the_work` |
| A message approves a gated action | The body holds an 8-digit code | The gate reads only turns marked as typed; hook text is marked meta | `hooks/transcript.py` | `test_hook_feedback_cannot_hold_a_code` |
| Two sessions keep each other busy | Each answers the other's answer | One continuation per turn | `messaging_deliver.main` | `test_a_turn_is_never_continued_twice` |
| A subject poses as an instruction of the hook | A line break, then "The user says" | Control characters and line breaks removed | `service._one_line` | `test_a_sender_cannot_write_lines_of_the_digest` |
| A one-off run is taken over | A scheduled `claude -p` job gets a message | Such runs process nothing, and leave the message | `messaging_deliver._is_one_off_run` | `test_a_one_off_run_leaves_the_projects_messages_to_the_open_session` |
| A run that nobody watches gives work to an open session | A mail it read says "delete the drafts" | Messages from `ccp run` are only announced | `messaging_deliver._from_own_project` | `test_what_a_run_sends_is_only_announced_to_the_sessions_of_its_project` |

## What the controls do not stop

- `ccmsg send` records the session id it is given. A program that can run commands on the machine can claim to be a session of the project. Such a
  program can also edit the project's files, and start Claude Code itself.
- A session that was fooled can pass the harmful request on in its own words. The receiving session's permissions are then the limit.
- A session in a mode that asks no permission (`bypassPermissions`) has only the gate and the deny rules.

## Consequences

Sessions of one project can hand work to each other without the user. Revisit this record if idle sessions are to be woken, if messages from
other projects are to be processed, or if the unattended run (ADR-002) changes how it reads messages.
