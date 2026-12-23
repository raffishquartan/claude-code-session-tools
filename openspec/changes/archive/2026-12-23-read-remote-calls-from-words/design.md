## Context

The hook parses a line into commands and follows wrappers, nested shells and commands other programs run. The rules
for `gh`, `curl` and `wget` did not use that: they were patterns over the whole line.

## Goals / Non-Goals

Goals: find every spelling of what these rules already refuse; refuse everything refused today; finish inside the
hook's timeout; make no network call of its own.

Non-goals: other `gh` actions that delete (`issue`, `label`, `cache`, `run`, `secret`, `pr merge --delete-branch`,
GraphQL mutations) or `gh api` with POST or PUT, which need a decision by the user; fewer refusals of text that only
quotes a command.

## Decisions

### D1. Parsed words in addition to the patterns

The scan notes a rule for each command it reads, and each rule fires on that or on its old pattern. Dropping the
patterns would allow lines the parser cannot read.

### D2. Options are read as the tool reads them

A short option may be in a cluster (`-sXDELETE`), with its value glued or in the next word. Each tool has a table of
the letters that take a value, so a value is not read as an option. Long options have no such table: the word after
one is also read on its own, which can only add a refusal. Starts of long options count where a version of the tool
accepts them.

### D3. Variables

A variable the line sets once to fixed text is written out, and an unquoted one is split into words. A method held in
any other variable is not known and is allowed, as before: refusing it would refuse every script-like loop.

### D4. `curl -G`

With `-G` the data goes into the address and the request is a read, so the new reading leaves `-d` alone there. The
old pattern still refuses `curl -G -d x`.

### D5. `http` and `xh`

A changing method is refused when it is written out. A request that becomes a POST because it has data items is not
found: telling items from other operands needs each version's option table.

### D6. `git update-ref`

`--stdin` is refused whatever feeds it, because its instructions are not read. An all-zero new value removes the ref.
It has the rule name of the force delete, since it skips the same merge check.

### D7. `xargs git branch`

The options may come from the input. It is refused only when the command shows no option itself, so
`git branch --merged | xargs git branch -d` stays allowed. The input of that form could still add a force option.

### D8. Python

Literal git commands given to a shell-out call in inline Python are checked by the two git rules only. The arguments
in a list are quoted, so text in a commit message is not read as shell. The first item is not: with `shell=True` it
is a command line.

### D9. Time

Reading the options is linear, and the existing 1.5 s timer covers the rest. Variables written out to more than
1,000,000 characters are refused, because the timer cannot interrupt the joining and splitting of long text. A remote ref removal found by
`git send-pack` or in Python is refused without the merged-branch query.

## Risks

- A local API test with `curl --json` or `-F` is refused, as it is with `-d`. The history replay holds none.
- A heredoc that writes text about `git update-ref -d` next to code is refused, as with `git branch -D`: 2 distinct
  commands among 103,576 in the replay.
