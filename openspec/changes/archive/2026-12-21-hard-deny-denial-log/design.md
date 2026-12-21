# Design

## Context

See proposal.md for the motivation. The relevant current structure:

- `src/hooks/bash_hard_deny.py`: `check_command(command, ctx)` returns a message string or
  `None`. `main()` prints the message and exits 2, and writes no telemetry. `_Scan.opaque` is one
  boolean set from about a dozen places. `unresolvable_delete` is one boolean set from five.
- The 260 tests in `tests/test_bash_hard_deny*.py` mostly drive `main()` with JSON on stdin. Once
  `main()` logs, they would write to whatever telemetry directory is current.
  `telemetry_store._DEFAULT_HOOKS_DIR` is computed at import time and `tests/conftest.py` does not
  set `CCST_HOOKS_DIR`.
- `telemetry_store.connect` applies `CREATE TABLE IF NOT EXISTS` DDL and has no column-migration
  step. `bash_security_review._emit_telemetry` is the model for a hook writing a row
  (`input_hash = "sha256:<hex>"`, from `hooks.cache.sha256_command`).
- `command_recovery` reads only rows with hook `bash-security-review` (`_HOOK`).
- The README says telemetry stores only a hash of each command.

## Goals / Non-Goals

**Goals:**
- Name the rule and the kind of trigger in every refusal, using fixed identifiers.
- Log every refusal so false refusals can be counted by cause with `ccst telemetry query`.
- Prove that nothing that was blocked becomes allowed, and nothing allowed becomes blocked.

**Non-Goals:**
- Any change to what the hook blocks or allows. See "Deferred" below.
- Logging allowed commands.
- Storing command text.

## Decisions

### D1. A structured refusal behind the existing string API

Add `Denial(rule: str, trigger: tuple[str, ...], message: str)` and
`check_command_detailed(command, ctx) -> Denial | None`. `check_command` becomes a thin wrapper
returning `denial.message`, so its callers and tests keep working. Each `return` in today's
`check_command` becomes a `Denial` with the rule identifier from the spec list. Messages are
unchanged except for one final line, `bash-hard-deny rule: <rule> (<trigger>, ...)`, appended by
one helper so the format cannot drift between rules.

Alternative: parse the rule back out of the message text. Rejected, because it is fragile and
messages are prose.

### D2. Trigger identifiers come from fixed lists only

`_Scan.opaque: bool` becomes a list of opacity identifiers with an `opaque` property (non-empty).
Each place that set `opaque = True` appends its identifier instead. `unresolvable_delete` gets a
parallel list of reasons. The identifiers are string constants in the module, and the spec lists
them. The one parameterised form is `opaque-runner:<name>`, where `<name>` is the member of
`_OPAQUE_RUNNERS` that matched. That is the hook's own constant, already lower-cased, never the
command's spelling. The mention word becomes `mention:<word>`, the lower-cased match of
`_OPAQUE_DELETE_MENTION_RE`. That regex has a finite language (delete verbs, `-delete`, `-exec`,
`xargs`, delete-call names), and it is folded through a fixed mapping to one canonical identifier
per alternative, so arbitrary command text can never reach it. Variable names, paths and
arguments never go into a trigger. Where the agent benefits from seeing them, they appear only in
the stderr message text, which is how today's messages already behave.

Order of identifiers: as encountered by the scan, de-duplicated, capped at 5 in the log so
`detail` stays short (at most 200 characters by construction).

### D3. Telemetry write

`main()` calls `check_command_detailed` and, on a refusal, calls `hooks.telemetry.log_event`
with hook `bash-hard-deny`, event `PreToolUse`, tool `Bash`, the payload session id,
`_shorten_cwd(cwd)`, decision `deny`, cache `none`, verdict = rule,
`input_hash = "sha256:" + sha256_command(command)`, and `detail = "trigger=" + ",".join(trigger)`.
It then prints and returns 2. `log_event` already swallows `OSError` and `sqlite3.Error`. The
hook also wraps the call in its existing broad `except` path, so a failed write cannot turn a
refusal into an allow, and the refusal is printed even if logging raises something unexpected.
The analysis-error path logs rule `analysis-error` with trigger `exception:<TypeName>`. The type
name is a Python class name and is the only part kept; the exception text stays in stderr only.

### D4. The `detail` column, safe under concurrent first opens

`_DDL` gains `detail TEXT NOT NULL DEFAULT ''` for new stores. `connect` then calls the existing
shared helper `db.add_missing_columns(conn, "telemetry_events", {"detail": ...})`. The helper
learns to treat `sqlite3.OperationalError` containing `duplicate column name` as done, because
that error means a concurrent opener added the column first. Every store that uses the helper
gains the same safety. The connection already has a busy timeout, so the `ALTER`'s write lock
waits instead of failing. Tests cover a second `connect` on an old-DDL file, and a concurrent add
simulated with a connection whose `PRAGMA table_info` is stale. That second test runs both in
`tests/test_db.py` and through `telemetry_store.connect`. A further test checks that other
`ALTER` errors are still raised.

The change is additive: older code inserts named columns and gets the default, and `SELECT *`
readers use dict rows. Under the version policy this is minor, and no doctor FAIL is needed.

### D5. Reading refusals back

`ccst telemetry query --detail` appends ` detail=<text>` to each printed row. Without the flag the
output is byte-identical. `command_recovery._HOOK` becomes a tuple
`("bash-security-review", "bash-hard-deny")` used with `IN`. The hash format is the same, so
recovery works unchanged.

### D6. Pinning outcomes

Before any code change, harvest every command string the existing hook tests pass to `main()` or
`check_command`, using a throwaway pytest plugin outside the repo that wraps `check_command`.
Record each one's outcome under a fixed context: no scratchpad, cwd `/home/alice/project-alpha`,
and `refusal_reason` stubbed so no network is used. Store the result as
`tests/data/bash_hard_deny_outcomes.json`. Strings containing a temporary path or anything the
personal-details check rejects are dropped: they depend on files the original test created, and
temp paths can contain the local username. A new test replays the file and asserts each outcome.
It also asserts that every refusal carries a rule from the spec list. The test's docstring states
the method's limits:
- outcomes are pinned only under the fixed context, so scratchpad-relative behaviour is still
  covered only by the original tests;
- strings that depend on files created by the original tests are excluded;
- the corpus is a snapshot and grows only when someone regenerates it.

Alternative: rely only on the existing tests passing unchanged. They already assert outcomes, but
a single replay of all of them makes the "no behaviour change" claim directly checkable now and
for the deferred fix later.

## Risks / Trade-offs

- [Hook tests write to a real telemetry store] → The autouse fixture sets `CCST_HOOKS_DIR` to a
  temporary directory for every test, and one test asserts the import-time default is never
  opened.
- [The refusal line changes message text that some test matches exactly] → The line is appended
  at the end. Tests that compare whole messages are updated in the same task, which reveals any.
- [A trigger list misses a place that sets `opaque`] → Every assignment site is converted, and a
  test asserts that a refusal with rule `delete-opaque` always has at least one opacity
  identifier.
- [The log adds latency on refusal] → One local SQLite insert through the shared helper, only
  when refusing.

## Deferred: fixing the false refusals

Withdrawn from this change after the adversarial review of 2026-12-21. Kept here so the follow-up
design starts from the findings, not from scratch.

Motivating false refusal: `CMD="ccst pdata add --project project-alpha --group notes --title x";
for i in 1 2 3; do $CMD; done; ccst pdata list --project project-alpha --limit 5`. It is refused
as a delete outside the scratchpad, because a dynamic command word matches every delete verb.
Other confirmed false refusals: `awk '{print $1}' notes.txt | grep -c unlink`,
`grep -n "os.remove" src/foo.py | awk -F: '{print $1}'`,
`make test && git log --oneline | grep -i "rm "`,
`ssh host-alpha 'ls /var/log'; echo "remember to rm the cache later"`.

Withdrawn designs, and why:

- **Resolving `$CMD` from a leading fixed assignment.**
  - A raw-text check for other assignments is beaten by quoting (`printf -v "C""MD" rm`,
    `read C''MD`, a literal `eval "C""MD=rm"`, `export C\MD=rm`).
  - A resolved `sudo` value slips past rule 10, which is a raw-text regex.
  - The assumed word splitting is bash's, but the Bash tool may run zsh, which does not split an
    unquoted `$CMD` unless `SH_WORD_SPLIT` is set. On zsh the fix may not help the motivating
    case at all.
  - The draft spec and tasks also disagreed on whether a quoted `"$CMD"` holding `rm x` is a
    delete.
- **Searching only an opaque runner's own words when nothing else can feed it.**
  - The read-only list let code through: `git -c core.pager=...`, `git grep -O...`, and
    `printf -v` feeding `let`/`[[` by bare variable name.
  - The "safe by construction" argument ignored the process table: a runner can read the parent
    shell's command line.
- **Treating `awk` as ordinary when its program has no `system`, `|`, `>` or `@`.** The list of
  file options was a blacklist that missed `-W exec`, `-fFILE`, `--file=` and gawk long-option
  prefixes. Any follow-up needs a whitelist of options.
- **Tightening write-then-run to redirects and `tee`.**
  - It covered one of at least five ways to write a script (`python3 -c open(...)`, `sed w`,
    `dd of=`, `>&word` are not covered).
  - It would refuse common lines such as `uv run pytest -k test_unlink > log.txt`.
  - The suggested direction: treat a shell, interpreter or `source` given a script operand that
    does not exist yet as opaque.

Pre-existing gaps found during the investigation, all allowed today and unchanged here:
- `echo "rm -rf ~" > s.sh; bash s.sh`
- `printf 'x:\n\trm -rf ~\n' > Makefile && make x`
- `bash -c "sudo whoami"`
- `git -c core.pager='rm -rf ~' log`

The telemetry added here is meant to show which of these patterns occur in practice before the
follow-up is designed.
