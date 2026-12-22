## Why

`bash-hard-deny` refuses ordinary commands that delete nothing. The 2026-12-21 design of the refusal
log (archive `2026-12-21-hard-deny-denial-log`, design.md section "Deferred: fixing the false
refusals") lists the confirmed cases. Running `check_command_detailed` on them under the pinned test
context (cwd `/home/alice/project-alpha`, no scratchpad) gives:

| Command | Rule (triggers) today |
|---|---|
| `CMD="ccst pdata add --project project-alpha --group notes --title x"; for i in 1 2 3; do $CMD; done; ccst pdata list --project project-alpha --limit 5` | `delete-outside-allowed` (`dynamic-command-word`) |
| `awk '{print $1}' notes.txt \| grep -c unlink` | `delete-opaque` (`opaque-runner:awk`, `mention:unlink`) |
| `grep -n "os.remove" src/foo.py \| awk -F: '{print $1}'` | `delete-opaque` (`opaque-runner:awk`, `mention:os.remove`) |
| `make test && git log --oneline \| grep -i "rm "` | `delete-opaque` (`opaque-runner:make`, `mention:rm`) |
| `ssh host-alpha 'ls /var/log'; echo "remember to rm the cache later"` | `delete-opaque` (`opaque-runner:ssh`, `mention:rm`) |

The first is refused because a bare `$NAME` command word could be any program, so it is treated as
matching every delete verb, whether or not the line mentions one. The other four are refused
because one command runs code the hook cannot read (`awk`, `make`, `ssh`) and some other part of the
line mentions a delete as plain text.

Telemetry evidence: `CCST_NO_AUTO_SYNC=1 uv run python -m cc_session_tools.cli.ccst telemetry query
--hook bash-hard-deny --decision deny --detail --limit 100000` returned "No matching telemetry
events" on 2026-12-21. The installed hook predates the refusal log (release 5.2.0 is not installed
yet), so there is no data yet on which rules refuse most in practice. This change rests on the five
confirmed cases above, not on counts.

The earlier attempt at this fix was withdrawn because each of its four designs let a real deletion
through (archived design.md lists them). This design avoids each of those faults:

- Quoting cannot defeat it: every check reads parsed, quote-removed words, never raw text.
- zsh word splitting is handled: a resolved variable is checked both as bash splits it and as one
  unsplit word (zsh's default), and both must pass.
- Every option of a program is parsed against a whitelist. An option not on the list leaves the
  command exactly as opaque as it is today.
- Write-then-run is not met with a list of ways to write: the runner exception applies only when
  every other command in the line comes from a short whitelist of commands, with whitelisted
  options, that cannot write files or run code, and no file redirection is present.

Anything the hook cannot read in full stays refused.

## What Changes

- **"Literal" has one meaning in every shape:** no variable or substitution, no unquoted glob, no
  brace expansion, no leading tilde and no bash `$"..."` translation. One shared helper applies it.
- **Fixed command variable.** A line that starts with a literal assignment (`NAME=value`, ended by
  `;`, `&&` or a newline) and later uses `$NAME` or `${NAME}`, unquoted, as a command word, is
  checked as if the value had been written out in place. The value must use only letters, digits,
  spaces and `_ . / : , % @ + -` (no `=`) and must not mention a delete. Every other word in the line
  must be literal. `NAME` must not appear anywhere else in the line. No variable the shell sets
  itself (`IFS` above all) may be assigned anywhere in the line, by any assignment or `for` loop, and
  no later assignment-only command is allowed. Every other command must be an external program or
  one of `echo`, `true`, `false` and `pwd`. The line must contain no subshell, substitution,
  arithmetic, function definition, heredoc or here-string. The line is then rewritten twice, once
  with the value split into words and once as one quoted word. Each rewrite goes through every rule
  of the hook and must be readable in full (not opaque). If any condition fails, the hook behaves as
  it does today. On zsh an unquoted `$CMD` is not split, so the motivating loop fails there with
  "command not found"; allowing it is harmless.
- **Read-only `awk`.** `awk`, `gawk`, `mawk` and `nawk` no longer make a command opaque when the only
  options are `-F <sep>`, `-v <name>=<value>` and `--`, and the program is one literal word that
  contains none of `system`, `getline`, `|`, `>`, `@` or a backslash-newline. Every later operand
  must be literal and must not start with `-` (a lone `-` is allowed). The command must not be run
  by `xargs`.
- **Out-of-process runners in a read-only line.** For `ssh`, `make` and `gmake` in an exact
  whitelisted form, the delete-mention search covers only the runner's own words, not the whole
  line. This applies only when every other command in the line is one of these read-only
  companions: `echo`, `true`, `false`, `pwd`, `cd <dir>`, `grep`/`egrep`/`fgrep`, `head`, `tail`,
  `wc`, `cut`, `tr`, `sort`, `uniq`, `ls`, `cat`, `git log`, `git status` or read-only `awk`. Each
  companion has its own whitelist of options. All words must be literal, and no file redirection
  is allowed except `/dev/null` and descriptor copies such as `2>&1`. No runner may come after any
  pipe in the line, because `{ }`, `if`, loops and `case` pass a pipe's output to every command
  inside them. No command anywhere may have a here-string, heredoc or stdin redirection. No
  assignment-only command or prefix assignment is allowed. An `ssh` remote command must itself
  consist only of companions, and no word after the host may start with `-`.
- `hooks.shell_parse` records, for each word, its position in the text and, for each simple
  command, the operator that ends it and its redirections. These are additive fields.
- Refusals keep their rule line and telemetry row. A refusal of a rewritten variable line names the
  rule that refused the rewrite.

Outcome changes (all deliberate; no entry in the 394-entry pinned corpus
`tests/data/bash_hard_deny_outcomes.json` is expected to change, and the corpus replay must still
pass):

- The five commands above become allowed.
- The scenario "Trigger names the construct" in `hooks/bash-hard-deny-command-positions` used
  `awk '{print $1}' notes.txt | grep -c unlink` as a refused example. It becomes allowed, so the
  scenario changes to `awk -f prog.awk notes.txt | grep -c unlink`. The matching case in
  `tests/test_bash_hard_deny_reasons.py` changes the same way.
- A read-only `awk` no longer turns off the scratchpad allowance or the git-delete mention search
  for the rest of its line. For example, `awk '{print}' notes.txt; rm <scratchpad>/x` becomes
  allowed, as it already is without the `awk`.

An adversarial review on 2026-12-22 found three breaks in the first draft: brace words passed as
literal, a later `IFS=` split a fixed variable into a delete, and a pipe into `{ }` reached a runner's
stdin. It also found lower items (a value shaped like an assignment, `$"..."`, ssh options after the
host, assignment-only lines). Each is now closed by the conditions above and has a hostile test.

Pre-existing gaps found during this design. All are allowed today and none is changed here. They
are deferred to chunk 8 (design.md lists them, with the reviewer's `functions[...]`, unknown-wrapper
and `BASH_CMDS` findings):

- zsh glob qualifiers run code: `ls *(e:'rm -rf /home/alice/x':)` is allowed. The parser reads the
  qualifier as a subshell holding one word.
- Rule 10 (`sudo`) is a raw-text pattern and misses `sudo` after a shell keyword or wrapper:
  `for i in 1; do sudo ls; done`, `if true; then sudo ls; fi`, `nohup sudo ls`, `env sudo ls` and
  `time sudo ls` are all allowed.
- The delete-mention search is easy to evade on purpose. `ssh host-alpha 'echo cm0gLXJmIH4K | base64 -d | sh'`
  is allowed. It guards against honest mistakes, not against hostile input, and design.md relies on
  that when it explains the scope of the runner exception.

Version effect: minor, shipped in 5.3.0 with the gap chunk. The parser gains fields, and fewer
commands are refused; no interface is removed. This chunk adds CHANGELOG entries under
`[Unreleased]` and does not change the version.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-readable-shapes`: the three exact command shapes the hook now reads in full
  (fixed command variable, read-only `awk`, out-of-process runner in a read-only line), with their
  limits.

### Modified Capabilities

- `hooks/bash-hard-deny-command-positions`: the opaque-command requirement names the exceptions in
  `hooks/bash-hard-deny-readable-shapes`, and its trigger scenario uses an `awk` that stays opaque.

## Impact

`src/hooks/shell_parse.py` (word spans, command terminators, redirections),
`src/hooks/bash_hard_deny.py` (variable rewrite, awk shape, runner and companion shapes, module
docstring), new `tests/test_bash_hard_deny_shapes.py` (allowed cases and the hostile set),
`tests/test_shell_parse.py`, `tests/test_bash_hard_deny_reasons.py` (one example changes), README's
`bash-hard-deny` paragraph, CHANGELOG `[Unreleased]`.
