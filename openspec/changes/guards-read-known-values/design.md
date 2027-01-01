## Context

Both guards read a command line without running it. A word that holds a variable was unknown to the gate, so any line that also named a
gate file needed a code. `bash-hard-deny` searches the whole text of a line it cannot read for words that delete.

## Decisions

**D1. A value is known only in the plainest shape.** The line begins with `NAME=value` statements, and after them the name appears only as
`$NAME` or `${NAME}`. The value has no blanks, globs, colons or braces, and the line holds no command that can change a variable without
naming it (`eval`, `source`, `read`, `unset`, `typeset`, `ln`, ...). Everything else is unknown, and treated as before. The first version listed what
makes a value unknown. A security review found more than thirty lines that this list missed, so the rule now lists what is allowed.

**D2. The path as written is always checked too.** `~/.claude/hooks/$D` is a gate file whatever `D` is. An unknown path is a gate file when
the line names one, or when its ending fits a folder that the line names. Paths are compared without regard to case, and through links.

**D3. File names are only forgiven next to a heredoc.** When a line is suspect only because it writes a heredoc and runs code, a verb that
begins a file's name, `-delete` inside a name, and `xargs` with a program that prints are no mentions. In any other line that cannot be read,
the ending can be cut off again (`$X:r` in zsh), so the search stays as it was.

**D4. Only `cat > NAME.md <<E` is a document**, and only if no other command in the line holds its name or `.md`, apart from commands that print
files. `.txt` files are out: `CMakeLists.txt` is code. A name that is already a link is out.

**D4a. `./$h` is read script by script.** In a line that is one loop over script names in the current folder, the names and patterns are
looked up, and each script is read like one named in full. Any other loop is refused as before.

**D5. Unavailable means ask.** Blocking would stop all work when the model is down. Allowing hides that a check was skipped. An unknown
value of the setting means ask. An answer without a verdict counts as unavailable. With `CCST_REVIEW_BLOCK=1`, a review that breaks or gives no
verdict still needs a code, as before.

**D6. Records are written in a thread that is waited for one second.** A record lost to a locked database is worth less than the verdict. The
model call is over 38 seconds after the review began, which leaves room to check a code and answer within 45 seconds.

## Not done

- A Python heredoc that names a gate file next to code that writes still needs a code. Reading which file the code writes needs more than the
  command line. Create the script with the Write tool and run it in a separate call.
- `for c in push; do git $c origin main; done` is still not seen as a push by the gate.

## Risks

- A document could be run by a script the line also starts, without being named. That script was already able to read any file on disk.
- The files that a loop matches are looked up before the line runs. A script that an earlier script of the loop writes is not read.
- More commands prompt while the model is unreachable. That is the purpose, and `allow` turns it off.
