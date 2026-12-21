# Tasks

Hook tests call `check_command`/`check_command_detailed` or feed `main()` JSON on stdin. No test
or manual check runs a command the hook is expected to block. Test strings live in test files,
never on a Bash command line: the live hook refuses a Bash call whose text mentions a delete next
to an opaque runner. Every task ends by running `CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest -q
tests/test_bash_hard_deny*.py tests/test_shell_parse.py < /dev/null`, which must pass, including
the 394-entry corpus replay.

## 1. Parser fields

- [x] 1.1 Red: tests in `tests/test_shell_parse.py` for `Word.span` (top-level words index the
  original text, including `$CMD` and `${CMD}`), `SimpleCommand.terminator` (`;`, `&&`, `||`, `|`,
  `|&`, `&`, newline, end of text) and `SimpleCommand.redirects` (`>/dev/null`, `2>&1` read as
  `(">&", "1")`, `>&file`, `<`, `<<<`, `<<`). Verify: they fail.
- [x] 1.2 Green: implement D1 in `src/hooks/shell_parse.py`, with additive fields and defaults.
  Verify: 1.1 passes and every existing parser and hook test passes unchanged.

## 2. Name lists

- [x] 2.1 Add `_SHELL_BUILTINS` and `_SHELL_MANAGED_NAMES` (D5), with comments citing the manuals.
  Add `tests/test_bash_hard_deny_shell_names.py`: for each installed shell it asks the shell for its
  builtins, reserved words and start-up variables (zsh after loading every module it ships) and
  asserts each is in the constant; the test is skipped when that shell is absent. Verify: it passes
  with `/bin/bash` and `/bin/zsh`.

## 2b. Literal helper and review findings

- [x] 2b.1 Add `_is_literal(word)` (D0) with unit tests: brace, glob, tilde, `$"` and dynamic words
  are not literal; quoted `'{print $1}'` is. Every shape uses only this helper. Hostile tests for
  every finding of the 2026-12-22 review are listed in 3.1, 4.1 and 5.1 (marked "review").

## 3. Read-only awk (shape B)

- [x] 3.1 Red: new `tests/test_bash_hard_deny_shapes.py`, awk section:
  - Allowed: both awk scenarios in the readable-shapes spec, `awk -v n=1 -F, '{print $n}' a.csv; echo rm`
    and `find . -name '*.txt' -exec awk '{print}' {} \; ; echo rm`.
  - Blocked, the hostile set: every command in the scenarios "awk running code" and "awk options
    outside the whitelist", plus `awk $'BEGIN{\x73ystem("rm x")}'`, `awk "$P" f; echo rm`,
    `awk -- -f prog.awk; echo rm`, `awk '{print}' -f prog.awk; echo rm`, `xargs awk '{print}'; echo rm`,
    `awk 'BEGIN{f="system"; @f("rm x")}'`, `awk 'BEGIN{print "x" |& "sh"}'; echo rm`,
    `awk -vx=1 -W exec prog.awk; echo rm` and a program split as `sys\` plus a newline plus `tem("rm x")`;
    review: `awk -F {:,'BEGIN{system("rm x")}'} '{print}' f`, `awk * f; echo rm`, `awk -F * f; echo rm`,
    `awk -v x=* '{print}' f; echo rm` and `awk $"{print}" f; echo rm`.
  Verify: the allowed cases fail and the blocked cases pass.
- [x] 3.2 Green: implement D3 (`_awk_is_read_only`, used in `_scan_command`). Verify: 3.1 passes.
- [x] 3.3 Update the "Trigger names the construct" case in `tests/test_bash_hard_deny_reasons.py` to
  `awk -f prog.awk notes.txt | grep -c unlink`, as the modified command-positions spec says. Add a
  test that `awk '{print}' notes.txt; rm <scratchpad>/x` is allowed in the scratchpad test context.
  Verify: tests pass.

## 4. Runner in a read-only line (shape C)

- [x] 4.1 Red: `tests/test_bash_hard_deny_shapes.py`, runner section:
  - Allowed: both runner scenarios in the spec, plus `if make test; then echo ok; else echo "rm failed"; fi`,
    `make -j4 test 2>&1 | tail -n 20; echo rm`, `cd /home/alice/project-alpha && make -C sub test; echo rm`
    and `ssh -p 2222 -l alice host-alpha 'grep -c ERROR /var/log/app.log'; echo unlink`.
  - Blocked, the hostile set: every command in the spec scenarios "The runner's own words mention a
    delete", "A file written for the runner in the same line", "Text fed to the runner" and "ssh
    options or remote commands that run code", plus:
    - `make test > Makefile.bak; echo rm` (file redirect) and `make test; echo rm > notes.txt`;
    - `make test; sort -o out.txt in.txt; echo rm`, `make test; sort --compress-program=x f; echo rm`
      and `make test; uniq a b; echo rm`;
    - `make test; git -c core.pager=less log; echo rm` and `make test; git grep -Oless x; echo rm`;
    - `make test; tee f < /dev/null; echo rm`, `make test; printf -v X rm; echo rm` and
      `make --eval='x:' x; echo rm`;
    - `make VAR=1 x; echo rm`, `make x; echo "$(date) rm"`, `make x; ( echo rm )` and
      `GIT_PAGER=less git log | head; make x; echo rm`;
    - `ssh host-alpha 'python3 -c "print(1)"'; echo rm`, `ssh -E log host-alpha ls; echo rm`,
      `ssh -J jump host-alpha ls; echo rm` and `ssh host-alpha; echo rm`;
    - `ls *(e:'true':); make x; echo rm` (a zsh glob qualifier read as a subshell);
    - review: `echo 'x: ; rm x' | uniq {-,Makefile}; make x`, `echo 'x: ; rm x' | sort {-o,Makefile}; make x`,
      `ssh {host-alpha,-oProxyCommand=x} ls; echo rm`, `ssh host-alpha -oProxyCommand=x ls; echo rm`,
      `echo TEXT | { true; make shell; }; echo rm`, `echo TEXT | if true; then make shell; fi; echo rm`,
      `echo TEXT | while true; do make shell; done; echo rm`, `{ true; make shell; } <<< 'rm x'`,
      `{ true; make shell; } < f; echo rm`, `MAKEFLAGS=-k; make test; echo rm` and `make ~/x; echo rm`.
  Verify: the allowed cases fail and the blocked cases pass.
- [x] 4.2 Green: implement D4 (`_runner_own_words`, the companion whitelists, and its use in
  `_check_parsed_deletes`). Verify: 4.1 passes.

## 5. Fixed command variable (shape A)

- [x] 5.1 Red: `tests/test_bash_hard_deny_shapes.py`, variable section:
  - Allowed: the loop scenario, `CMD="uv run pytest -q"; $CMD; echo rm` and
    `A=ls B=pwd; $A -la; ${B}`.
  - Blocked, the hostile set: every command in the variable scenarios of the spec, plus:
    - `CMD=ls; unset CMD; $CMD rm -rf x`, `CMD=ls; for CMD in rm; do $CMD -rf x; done`,
      `CMD=ls; declare -n r=C"MD"; r=rm; $CMD -rf x` and `CMD=ls; CMD+=" -rf x"; $CMD`;
    - `CMD=ls; X=C; Y=MD; eval "$X$Y=rm"; $CMD -rf x` and `CMD=ls; if false; then CMD=rm; fi; $CMD -rf x`;
    - `CMD=ls; source ./env.sh; $CMD; echo rm`, `CMD=ls; cd /x; $CMD; echo rm` and
      `CMD=ls; : ${CMD:=rm}; $CMD -rf x`;
    - `CMD=ls; echo $[CMD=5]; $CMD; echo rm`, `CMD=ls IFS=s; $CMD; echo rm` and `CMD=ls | true; $CMD; echo rm`;
    - `false && CMD=ls; $CMD; echo rm`, `CMD=ls & $CMD; echo rm` and `CMD=$(echo ls); $CMD; echo rm`;
    - `CMD='l*'; $CMD; echo rm`, `CMD="ls;rm x"; $CMD`, `CMD="X=1 rm x"; $CMD` and `CMD=read; $CMD x; echo rm`;
    - `CMD=bash; $CMD -c 'rm x'`, `CMD=ssh; $CMD h ls; echo rm`, `CMD="ls"; "$CMD"; echo rm` and
      `CMD=ls; $CMD "$f"; echo rm`;
    - `CMD="git -c core.pager=rm log"; $CMD` and `CMD=ls; ls *(e:'CMD=rm':); $CMD -rf x`;
    - review: `CMD=rm_-rf_/home/alice/project; IFS=_; $CMD`, `CMD=unlinkXnotes.txt; IFS=X; $CMD`,
      `CMD=rm_x; for IFS in _; do $CMD; done`, `IFS=_ CMD=rm_x; $CMD`, `CMD=rm_x; IFS=_ true; $CMD`,
      `CMD=A=./x; $CMD; echo rm`, `CMD=ls; echo {a,b}; $CMD; echo rm` and `CMD=ls; X=1; $CMD; echo rm`.
  - The sudo scenario asserts rule `delete-outside-allowed` and trigger `dynamic-command-word`.
  - For the loop scenario, a test that each use-site span indexes `$CMD` in the original text.
  Verify: the allowed cases fail and the blocked cases pass.
- [x] 5.2 Green: implement D2 (`_rewrite_fixed_command_variables` and the gate on the original's
  refusal in `check_command_detailed`). Verify: 5.1 passes. A refusal of a rewritten line, run
  through `main()`, still prints the rule line and writes one telemetry row with the original
  command's hash (a test in `tests/test_bash_hard_deny_log.py`).

## 6. Documentation

- [x] 6.1 Update the module docstring of `bash_hard_deny.py` (the three shapes and their limits),
  README's `bash-hard-deny` paragraph (one sentence per shape and its limit), and CHANGELOG
  `## [Unreleased]` under `### Fixed` (false refusals, naming the three shapes and that the version
  is set by the 5.3.0 release chunk). Verify: `uv run --extra dev pytest -q tests/test_ccst_hooks*.py`
  passes.

## 7. Full verification

- [x] 7.1 `CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest -q < /dev/null` and
  `uv run --extra dev mypy src` exit 0.
- [x] 7.2 `tests/data/bash_hard_deny_outcomes.json` is unchanged (`git diff --exit-code` on it), and
  its replay passes.
- [x] 7.3 `openspec validate fix-hard-deny-false-refusals --strict`, then sync specs and archive the
  change. Then `python3 scripts/check_pii.py --require-terms` is clean, then commit.
