## Context

Both guards read a command line without running it. A word that holds a variable was unknown to the gate, so any line that also named a
gate file needed a code. `bash-hard-deny` searches the whole text of a line it cannot read for words that delete.

## Decisions

**D1. A value is known only when nothing can change it.** The variable is set exactly once in the whole text of the line (nested code
included), is not already in the environment, is not filled by `read` or similar, and the line has no `eval`, `source` or `.`. A value may be built
from other known values. Loop variables have every value of the loop, at most 50. Anything else is unknown, and treated as before.

**D2. An unknown written path is a gate file when its ending fits.** `$D/settings.json` counts when the line names a folder that `$D`
could be, such as `~/.claude`. Before, only a line with the whole path written in one piece counted.

**D3. File names, not words.** The exceptions are tied to the shape of a file name: the verb begins the name and a known ending follows, or
`-delete` stands inside a word. `rm x.md` and `--delete` still count. So does every call in code, such as `os.unlink(...)`.

**D4. Only `cat > NAME.md <<E` is a document.** Other heredocs stay suspect, because their text may be a script. A document that the line
runs, by name or by a pattern that could match it, is suspect too.

**D5. Unavailable means ask.** Blocking would stop all work when the model is down. Allowing hides that a check was skipped. An unknown
value of the setting means ask. With `CCST_REVIEW_BLOCK=1`, a review that breaks still needs a code, as before.

**D6. Records are written in a thread that is waited for one second.** A record lost to a locked database is worth less than the verdict. The
model call is over 38 seconds after the review began, which leaves room to check a code and answer within 45 seconds.

## Not done

- A Python heredoc that names a gate file next to code that writes still needs a code. Reading which file the code writes needs more than the
  command line. Create the script with the Write tool and run it in a separate call.
- `for c in push; do git $c origin main; done` is still not seen as a push by the gate.

## Risks

- A document could be run by a script the line also starts, without being named. That script was already able to read any file on disk.
- More commands prompt while the model is unreachable. That is the purpose, and `allow` turns it off.
