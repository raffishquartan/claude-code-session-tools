## Context

The script-file check splits the raw line on blanks and compares words with a list of interpreter names. The
command parser already records every path a line executes, for the write-then-run rule.

## Goals / Non-Goals

Goals: read the file however it is run; find deletes in any command position of a shell script; refuse
everything refused today; finish inside the hook's timeout.

Non-goals: scripts run by a script; following `cd`; text in a script that only names a delete or move.

## Decisions

### D1. Beside the old check, from the recorded executions

The raw-word check stays, so nothing loosens. After it, each literal path the parser recorded as a program is
read once: run by path, sourced, given to an interpreter, or redirected into one. Paths are resolved against
the directory the command starts in.

### D2. Language of a file run by its path

The interpreter in the first line decides, then the suffix, then shell, which is what a shell does with a
file that has no such line. A NUL byte in the first line marks a binary, as in bash; a later one does not stop
a shell, so the script is still read, with the NUL bytes removed.

### D3. Files spelled from the home folder are left out

`python3 ~/...` is how personal scripts and the scripts of installed skills are run, and some delete by
design: one shipped with this package moves sessions and removes the originals. The old check never resolved
`~` either. Inside code texts (`bash -c '...'`) such a path was already read and still is.

### D4. Deletes held in a variable

The history replay decided this. Counting every delete the parse finds would newly refuse about 220
commands, nearly all runs of three check scripts whose deletes all name variables, such as
`trap 'rm -f "$tmp"' EXIT`.
A delete is therefore left out when every target starts with a variable, except `$HOME`, `$PWD`, `$OLDPWD`, a
loop variable over literal words, and a variable set once to literal text. Positional parameters and command
substitutions count. The older pattern still refuses `rm "$x"` where it did before.

### D5. Time

The shell parser is linear, about 0.7 s for 200,000 characters. Longer scripts are not parsed: they are refused
when they name a delete once quotes and backslashes are taken out. The existing 2 s timer covers many files;
a file named many times in one line is read once.

### D6. Data that names a delete or move stays refused

A script whose heredoc or string names a delete or move is harmless only if nothing runs that text, and the
previous change showed that this cannot be proved. It is not attempted.

## Risks

A project script that clears a literal folder is newly refused when run as `./build.sh`, as `bash build.sh`
already was. In the replay this is 24 of 103,576 commands, from 8 files, 4 of which are throwaway test probes.
