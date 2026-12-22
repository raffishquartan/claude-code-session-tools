# Tasks

Hook tests call `check_command`/`check_command_detailed` or feed `main()` JSON on stdin. No test or
manual check runs a command the hook is expected to block, and test strings live in test files,
never on a Bash command line. Shell behaviour is confirmed only with harmless `echo`/`print`
payloads. Every task ends by running `CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest -q
tests/test_bash_hard_deny*.py tests/test_shell_parse.py < /dev/null`, which must pass, including
the 394-entry corpus replay. If a corpus entry changes, stop: list it under "Corpus changes" below
with the reason (only a truly dangerous line may become refused), then regenerate the file.

Each closure starts with a red test of the gap (proposal.md and the 2026-12-22 review), then a
hostile sibling set, then the pinned allowed lines for that area.

## 1. Parser

- [x] 1.1 Red: `tests/test_shell_parse.py` cases for `Word.expansions` (`$X`, `${X}`, `${X:-d}`,
  `${X/a/b}`, `${!X}`, `${(e)X}`, `${~X}`, `$~X`, `$=X`, `$^X`, `${X@P}`, `$1`, `$_`, `$(...)`,
  backticks, `<(...)`, `=(...)`, `$((...))`), `Word.split_risk`, `Word.glob_groups`,
  `SimpleCommand.heredocs`, `SimpleCommand.procsub`, continuations (`$\<nl>X`, `$\<nl>'\x72m'`,
  `"$\<nl>X"`, `$C\<nl>MD`, `<\<nl><< EOF` read as `<<<`, `&\<nl>&`, `<\<nl>(`, `E\<nl>OF`
  delimiter; kept in `'...'`, `$'...'` and comments) and glued groups (`ls *(.)` is one command,
  `f()` still a function, `a=(x y)` unchanged). Verify: they fail.
- [x] 1.2 Green: implement D2. Verify: 1.1 passes; every existing parser and hook test passes.

## 2. Line-built code and program channels (D3, D4, D5)

- [x] 2.1 Red: new `tests/test_bash_hard_deny_unreadable_code.py`: every scenario of the
  line-built and program-channel requirements, plus `printf -v X ...; eval "$X"`,
  `read X < f; eval "$X"`, `for c in $(cat f); do eval "$c"; done`, `: "$(cat f)"; eval "$_"`,
  `source <(cat f)`, `ssh host-alpha "$(cat f)"`, `awk "$(cat f)" notes.txt`, `watch "$(cat f)"`,
  `bash <<EOF` with `echo $(cat f)`, `... | python3 -`, `... | node`, `... | perl`, `... | julia`,
  `... | { true; sh; }`, `xargs -0 bash -c`, `sh <&3`, `bash /proc/self/fd/3`. Pinned allowed:
  `bash -c "ls $HOME"`, `python3 -c "print('$HOME')"`, `for f in *.py; do python3 "$f"; done`,
  `python3 --version`, `echo hi | python3 -c "..."`, `echo 'print(1)' | python3`,
  `cat <<'EOF' | python3` clean, `git log | grep x`, `find ... | xargs -I{} sh -c 'wc -l {}'`.
- [x] 2.2 Green: `hooks.hard_deny_code` (fed names, readers, readable producers), wired into the
  scan; rule `unreadable-code` in `RULES`.

## 3. Write then execute (D6)

- [x] 3.1 Red (temporary payload cwd): every scenario of the two write-then-execute requirements,
  plus `>&s.sh`, `>|`, `&>>`, `<>`, `dd of=s.sh`, `curl -o s.sh URL`, `wget URL/s.sh`,
  `exec 3>s.sh`, `> S.SH; bash s.sh`, `mv n s.sh`, `ln -sf n s.sh`, `sponge s.sh`, `tar xf a.tar`
  then `bash s.sh`, `PATH=.:$PATH ls` after writing `ls`, `uv run pytest` after writing
  `conftest.py`, `make` after writing `GNUmakefile`, `npm test` after writing `package.json`,
  `GIT_CONFIG_GLOBAL=c git log` after writing `c`, `NODE_OPTIONS='--require ./x.js' node -v` after
  writing `x.js`, `zsh -c ls` after writing `.zshenv`, an unquoted heredoc writer with `$(...)`,
  `printf '\x72m' > s.sh`, `echo -e ... > s.sh`, `sh < f` after writing `f`. Pinned allowed:
  existing-script lines, `cat > t.py <<'EOF'` clean then `python3 t.py`, `python3 gen.py >
  out.json`, `gcc -o a.out x.c && ./a.out`, `sed -i 's/a/b/' x.py && python3 x.py`.
- [x] 3.2 Green: writers, readable producers with exact rendering, executions, content checks,
  soft writers, `_check_script_file` resolving against the payload cwd.

## 4. zsh code, command table, decoders, further opacity (D7, D8, D9)

- [x] 4.1 Red: every scenario of the zsh, command-table, decoder and further-opacity requirements,
  plus `*(oe:...:)`, `*(O+fn)`, `${(%)X}`, `aliases[x]=y`, `BASH_ALIASES[x]=y`,
  `declare -A commands`, `hash x=/bin/echo`, `enable -f lib.so x`, `zmodload zsh/mapfile`, one
  case per decoder identifier, a decoder piped into `vim -es`, and the inline-interpreter scenarios
  (Python and Node literal shell-outs). Pinned allowed: `ls *(.)`, `ls *.txt(N)`, `ls *(Lk+100)`,
  `alias`, `hash`, `echo commands`, `base64 image.png > image.b64`, `... | base64 -d | wc -c`,
  `python3 -c "import subprocess; subprocess.run(['git','status'])"`.
- [x] 4.2 Green.

## 5. Privilege commands (D10)

- [x] 5.1 Red: new `tests/test_bash_hard_deny_privilege.py` with every scenario of
  `hooks/bash-hard-deny-privilege-commands`, plus `s\udo ls`, `$'\x73udo' ls`,
  `$\<nl>'\x73udo' ls`, `env -S 'sudo ls'`, `find . -exec sudo ls \;`, `echo x | xargs sudo ls`,
  `CMD="sudo ls"; for i in 1; do $CMD; done`. The denial-reasons test for `sudo ls` expects
  `privilege:sudo`.
- [x] 5.2 Green.

## 6. Wrappers, zsh grammar, options and values, dynamic words (D11, D12, D13)

- [x] 6.1 Red: wrapper and zsh-grammar scenarios of the command-positions delta, one delete and one
  privilege case per new wrapper, `uv run --unknown-flag rm x`, `faketime '2020-01-01' rm x`,
  `npx -c 'rm x'`, `nix-shell --run 'rm x'`, `hyperfine 'rm x'`; the delete-program and
  delete-option scenarios; the options-and-values scenarios (git `-c`, `--config-env`,
  `git config alias.x`, `rebase -x`, `GIT_PAGER`, `GIT_CONFIG_PARAMETERS`, `LESSOPEN`, `PS4`, a
  literal assignment value with `$(`, `watch`, `ssh` text, `emulate -c`); the computed-command-word
  scenarios. Pinned: every corpus `dynamic-command-word` refusal keeps its rule;
  `uv run --frozen --no-sync pytest -q`, `git clean -n`, `tar -czf a.tar.gz dir`,
  `rsync -a src/ dst/`, `S=/opt/tools; $S/report.sh --today`.
- [x] 6.2 Green: one wrapper table in `hooks/shell_names.py`, one git command-text helper shared
  with the git delete rules (their tests unchanged).

## 7. Mutation-style check of the new guards

- [x] 7.1 For each new guard (each `unreadable-code` trigger, privilege detection, delete
  programs and options, value scanning, wrappers, parser continuation and glued-group handling),
  disable it in a throwaway copy or with a monkeypatch and confirm at least one new test fails.
  Record the result in the agent worklog. Verify: every guard has a failing test when disabled.

## 8. Documentation, release prep, checks

- [x] 8.1 README "Safety hooks": the `unreadable-code` rule, parsed privilege commands, delete
  programs and options, wrappers, the accepted costs with the rewrite to use, and the known gaps
  with their reasons. Module docstring of `bash_hard_deny.py` updated.
- [x] 8.2 `test_pinned_allowed_lines`: every line in proposal.md's "Pinned allowed" list.
- [x] 8.3 Bump `pyproject.toml` to `5.3.0`, run `uv lock`, check the `uv.lock` self-entry.
- [x] 8.4 CHANGELOG: this change's entries, then `## [5.3.0] - 2026-12-22` covering chunk 7 and
  this change, with the sentence "The release that ships this (5.3.0) sets the version." removed;
  a fresh empty `## [Unreleased]`; compare links `v5.3.0...HEAD` and `v5.2.0...v5.3.0`; README
  version mentions if any.
- [x] 8.5 Full suite in the background (`< /dev/null`, no `-q`, wait for the summary line and exit
  code) and `uv run --extra dev mypy src` exit 0.
- [x] 8.6 `openspec validate`, sync specs, `openspec archive close-hard-deny-gaps`.
- [x] 8.7 `python3 scripts/check_pii.py --require-terms` passes; commit in logical commits, no
  push, no PR, no tag.

## Corpus changes

None. All 394 entries of `tests/data/bash_hard_deny_outcomes.json` keep their outcome; the
corpus-wide trigger test gained the new trigger vocabulary.

## Results recorded during apply

- Red evidence: the new hook tests run against the base branch's `src/` give 226 failures of 292
  (the rest are pinned allowed lines and lines already refused); the parser fidelity tests fail to
  import there.
- Mutation-style check (7.1): each of 24 guards, disabled in turn by a monkeypatch, makes at least
  one new test fail.
- History replay (92,504 unique local Bash commands, counts only): 463 newly refused (0.50%), 0
  newly allowed; breakdown in design.md "Implementation notes".
