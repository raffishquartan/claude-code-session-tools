## Context

The write-then-execute check treats any command that names a script as a possible writer of it,
unless that command itself runs the script. A runner's words include its code text, and the commands
in that text are recorded under their own ids, so the runner looked like a separate command that
names the script.

## Goals / Non-Goals

Goals: allow the listed shapes; keep every other refusal, whatever the reason it is refused today.

Non-goals: new detections; allowing heredoc text that names a delete next to code; `find -exec sh -c`
and `xargs sh -c` running a named script, which stay refused.

## Decisions

### D1. When a runner is not a writer

Every parsed code text is stored with the runner that was given it, with its commands indexed by the
names in their words. The runner is not a writer of a name when all of these hold:

- it is a shell, `eval`, `ssh`, `watch`, `trap`, `su` or `flock` (`su` stays refused by the privilege
  rule);
- the code text parsed, and is part of the runner's own words (text from a pipe is not);
- every occurrence of the name in the runner's words is matched by one in the commands of a single
  code text, and each of those commands runs the script, only marks or tests it (`chmod`, `test`, `[`,
  with no pipe, substitution or output file), or is itself a runner for which all of this holds;
- the line runs, in any position, no copy, move, link, fetch or extraction command the hook knows
  (`cp`, `scp`, `rsync`, `curl`, `tar`, ...) and no `xargs` or `parallel`, because the name written may
  not be spelled out (`cp x/s.sh dir/`, `find d -exec cp {} . \;`);
- in the line and the code texts, the name is not in an assignment, a loop, or output that is piped,
  substituted or written to a file, and matches no redirection target, or argument of a command that is
  not a known reader, with an expansion, glob or brace. A value that cannot be known, or a brace list,
  matches any name.

Script files named in a code text are read as those named in the line are, because the raw-text check
misses an interpreter behind a quote (`bash -c 'bash x.sh'`). The parsed commands of a code text are
used too, since the raw check reads only a bare interpreter name and an unadorned path. They are not
used outside a code text: `/bin/bash x.sh` was always allowed there, and refusing it would newly
refuse harmless commands (five in the local history).

The last two came from review of the first version, which allowed `scp s.sh host:; ssh host ./s.sh`.
Later review added names built inside a code text, redirection globs, and copies run by another
command. They leave some harmless lines refused (`cp a b; bash -c ./x.sh`), as before the change.

Accepted: `git pull`, `gh release download` and other tools the hook does not know as copiers. The line
without the runner was always allowed, so refusing only the runner form protects little. The README
says so.

Occurrences are counted, not just looked up, because a name may also reach a writer through a
variable: in `bash -c 'X=s.sh; cp a $X; ./s.sh'` one of the two occurrences is in an assignment, so
the line stays refused. Assignments, redirections, loop words, heredocs and words with an expansion
are never matched. `echo` and `cat` are not matched either, because their output can feed a writer.

Rejected: ignoring the runner's code text altogether. The nested commands are recorded, but names that
reach a writer through a variable are not, so refusals would be lost. Rejected: including git, since
`git config core.hooksPath x` stores the path it names.

### D2. `[`

The word `[` alone is not a glob. `-v` in bash, and arithmetic tests in zsh, can run a substitution held
in a value, so only forms that evaluate nothing are read as `test`: one word, a string or file test, a
string comparison, and arithmetic on integers, `$?` and `$#`. An unquoted expansion could add an
operator, so it keeps the word opaque. So does a quoted one that gives several words (`"$@"`,
`"${a[@]}"`) or evaluates a value (`"${a[$X]}"`, `"${a:X}"`, `"${!X}"`, `"$[X]"`). The word `test` is unchanged: it was always allowed.

### D3. Words in a scratchpad path

Before the search for links, renames and program calls, the path of each literal delete that passes the
scratchpad check is blanked. Only paths of letters, digits and `_./@+,:-` are blanked, so a path
between quotes that belong to two other strings cannot hide a call.

### D4. Git inspection

A separate list from the one used for write-then-execute, which includes `stash` and `pull`. Any
expansion, glob or brace in the arguments, `-c`, `--output`, `--ext-diff`, `--open-files-in-pager` and
`-O`, abbreviated or not, keep the allowance off.

### D5. `--help`

Only as the sole argument, for `rm`, `trash` and `git clean`. `unlink --help` stays refused: BSD
`unlink` may take it as a file name.

### D6. Heredoc text next to code

The hook cannot tell whether the other code runs the text, so the refusal stays and its message names
the two ways round it.

## Risks

A runner exemption is a loosening of a refusal that was catching some hostile lines by accident. The
tests hold a list of those lines (`test_a_script_the_line_may_write_stays_refused`), each refused
before and after. Local history was replayed before and after; see tasks.
