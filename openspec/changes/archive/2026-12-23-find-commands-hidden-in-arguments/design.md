## Context

The hook parses a line into commands and unwraps programs such as `nohup` that run their arguments. Programs it
does not know end the analysis of that command, so whatever they run is not seen.

## Goals / Non-Goals

Goals: read the command another program runs when its text is in the line; refuse everything refused today;
finish inside the hook's timeout.

Non-goals: commands in files other programs read; every program that can run a command; new `gh`, `curl` or git
rules.

## Decisions

### D1. New wrappers only add refusals

Reading a wrapper changes more than the command behind it. The write-then-run check treats an unknown program as
a possible writer of each file it names, so once `prlimit ./x.sh` is known only to run the file,
`prlimit ./x.sh; ./x.sh` would become allowed. A directory change or assignment behind the wrapper could also
drop a refusal elsewhere. The new wrappers are therefore in a table of their own and are read inside a guard: the
line's variables and directory state are put back afterwards, and the write-then-run check still sees an unknown
program. The same guard covers `fd -x`.

### D2. `fd -x` is `find -exec` from the root

The command is read as `find / -exec` would run it. A delete of a match is refused whatever folder `fd` searches,
because its search options are not followed.

### D3. Hidden text is a line of its own

An option value or shell escape is collected as text and checked after the line's own checks, by all the rules.
It cannot affect the line's own result, so it cannot loosen it. No delete is allowed there, not even in the
scratchpad or `/tmp`: the program decides the directory and the moment. A part only the shell knows is replaced by
a placeholder word. Five levels are followed; deeper nesting is refused.

### D4. Which input is read

Heredocs, here-strings, and the text of an `echo` or `printf` piped straight in. The words of an `echo` whose
exact output is not known, such as one with a backslash, are read as they stand, since that can only add a
refusal.

### D5. GNU `sed`

`e COMMAND` is read as a command. With `s/A/B/e` or a bare `e`, sed runs the text it has read, so the
replacement and the spelled-out input are read. Only the sed script is searched, not file operands.

### D6. `yarn` and `pnpm`

Both run a project script or an installed program by name. Only `rimraf` counts, because `rm` or `clean` there is
the package manager's own command or a project script.

### D7. Moves through a variable

The destination and sources are compared after writing out variables set once to fixed text, and `$TMPDIR` when
the line does not set it. A relative source is taken as temporary itself when the line changes to a temp-like
folder, so tidying inside a temp folder stays allowed. The first replay showed that case.

### D8. `crontab` is opaque only when it reads its input

`crontab -l | grep rm` stays allowed.

### D9. Time

Each pattern stays on one line of text, and distinct hidden commands are checked once. The existing 1.5 s timer
covers the rest. Padded lines through the whole hook process end in at most 1.9 s, and 2.4 s with three busy
processes per core.

## Risks

- A delete of a scratchpad file behind an option value is refused although the plain command is allowed.
- `rclone sync` and `rclone move` are refused without `--dry-run`.
- Moving a file into the scratchpad through a variable is refused, as it was with the path written out: 6 of
  103,576 commands in the replay. The replay holds almost no use of the other shapes, so it says little about them.
