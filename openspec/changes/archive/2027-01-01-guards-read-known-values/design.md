## Context

Both guards read a command line without running it. A word that holds a variable was unknown to the gate, so any line that also named a
gate file needed a code. `bash-hard-deny` searches the whole text of a line it cannot read for words that delete.

## Decisions

**D1. A value is known only in the plainest shape.** The line begins with `NAME=value` statements, which may be followed by one
`for NAME in a b`. After them the name appears only as `$NAME` or `${NAME}`, every other command is on a short list of programs that change no
variable, link or folder, and no expansion has an operator. The value has no blanks, globs, colons or braces. `S=$(mktemp -d)` counts as a
temporary folder. Everything else is unknown, and treated as before. Two earlier versions listed what makes a value unknown. Two security reviews
found more than forty lines that those lists missed, so the rule now lists what is allowed, for commands too.

**D2. The path as written is always checked too.** `~/.claude/hooks/$D` is a gate file whatever `D` is. An unknown path counts as a gate
file when the line names one, when its ending fits a folder that the line names, or when it begins with such a folder and goes on in a way that
could end as a gate file: `~/.claude/$F.json` counts, `~/.claude/$F.md` does not. Paths are compared without regard to case, and through links.

**D3. File names are only forgiven next to text.** When a line is suspect only because it shows a heredoc or writes one to a `.md` or `.txt`
file, and runs code, a verb that begins a file's name, `-delete` inside a name, and `xargs` with a program that prints are no mentions. In any
other line that cannot be read, the ending can be cut off again (`$X:r` in zsh), so the search stays as it was.

**D4. Only `cat > NAME.md <<E` is a document**, and only if no other command in the line holds its name, `.md`, a pattern or an expansion, apart
from commands that only print. `.txt` files are out: `CMakeLists.txt` is code. A name that is already a link is out, and so is a line that
changes folder.

**D4a. `./$h` is read script by script.** In a line that is one loop over script names in the current folder, and holds no other command than
`echo`, `printf` and tests, the names and patterns are looked up, and each script is read like one named in full. Any other loop is refused.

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
- An unknown `rm` or `mv` in a line that gives a whole gate folder to a variable needs a code, which can be one too many.
- More commands prompt while the model is unreachable. That is the purpose, and `allow` turns it off.
