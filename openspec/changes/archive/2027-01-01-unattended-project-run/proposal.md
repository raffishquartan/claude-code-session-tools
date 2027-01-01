## Why

A program cannot hand a project work. `ccp` needs a terminal and a person, and a `ccmsg` message waits until the user opens a session in the
project. An app with a "handle it" button, or a program that receives mail, needs a start that returns at once and an outcome it can read.

What was checked: a `claude -p` run with `--setting-sources ""`, its own `--settings` and `dontAsk` refused every write outside its folder, every
denied read, every shell command off its list, redirections and chained commands. Loading the user's settings instead would not do: a hook that
answers "allow" for commands it finds harmless approves them in `dontAsk` mode too.

## What Changes

- `ccp run PROJECT [--json] [--dry-run]` starts an unattended session that works through the project's waiting messages and returns at once. One run
  per project at a time. With nothing to do it starts nothing.
- `ccp stop PROJECT` ends it.
- `ccp status [PROJECT] [--json]` also shows what waits and how the last run went, per message, with the questions it left.
- A run has closed rules: read anywhere but listed secrets, write in the project but not its instruction files, `ccmsg` and `ccst pdata` for its own
  project. No network, sending, MCP or skill. Limits on time, money, runs per day and messages.
- What needs the user stays open and goes to no further run.
- Messages that a run sends are only announced, also to sessions of its own project.

## Capabilities

### New Capabilities

- `cli/project-run`: the unattended run, its limits and its report.

### Modified Capabilities

- `hooks/project-messages`: messages from a run are only announced.

## Impact

- New: `lib/orch_run.py`, `lib/run_store.py` (`ccp-runs.db`), `lib/run_limits.py`, the prompt `references/unattended-run.md`,
  `scripts/eval_unattended_run.py`. Changed: `lib/orch.py`, `cli/ccmsg.py`, `cli/ccst.py`, `hooks/messaging_deliver.py`, the orchestration skill.
- Decision record: `docs/adr/adr-002-unattended-project-run.md`.
