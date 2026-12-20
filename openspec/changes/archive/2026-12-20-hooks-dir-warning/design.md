## Context

A git hook cannot report its own absence, so the check has to live outside git.

## Goals / Non-Goals

Goal: warn in any repository, from the three places in the spec. Non-goal: repairing the setting,
or blocking a command.

## Decisions

- git resolves the value (`git config --type=path --show-scope --show-origin`), so include files,
  scopes, `-c` and `~` behave as for a real hook run. The fix names the file that holds the value,
  which also works for included files.
- The command is split with the existing `hooks.shell_parse` lexer. Only `-C`, `--git-dir`,
  `--work-tree` and `-c core.hooksPath=` are passed on to git.
- One hook name under two events; the output is `systemMessage` plus `additionalContext` with no
  permission decision.

## Self-review

- PreToolUse `additionalContext` reaches the assistant next to the tool result, so the command has
  run by then. The user sees `systemMessage` at once. Accepted: the requirement is to warn, not
  block; documented.
- An empty value makes git look for `/pre-commit`, so no hook runs although nothing is "missing".
  Reported as its own case.
- `/dev/null` is a deliberate way to disable hooks and is still reported, as the requirement says
  a non-folder warns. There is no per-repository silencing of the hook. Open.
- An unknown directory (`cd "$DIR"`) is skipped rather than checked in the session directory,
  which might name the wrong repository.
- `cd` inside a subshell is carried past the closing bracket, because the lexer flattens groups.
  It can check the wrong directory in that rare shape.
- A git call that hangs: each has a 1 s timeout inside the hook's 5 s limit.
- Parse or git errors are reported as "could not check" and logged, never raised.

## Risks / Trade-offs

Aliases, scripts, `bash -c`, `GIT_*` variables and other hook-running subcommands are not covered;
the session-start warning and `ccst doctor` still cover the repository.
