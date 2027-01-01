"""The readable shapes of bash-hard-deny (spec: hooks/bash-hard-deny-readable-shapes).

Each allowed case is a confirmed false refusal or a close variant. Each hostile case tries to get a
delete, code or a write-then-run past one shape, including every finding of the 2026-12-22
adversarial review (marked "review"). Strings are only analysed, never run.
"""
from __future__ import annotations

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, check_command_detailed
from hooks.hard_deny_shapes import _find_ok, _ssh_remote_command, fixed_variable_rewrites, is_literal
from hooks.shell_parse import split_commands

_CTX = HookContext(cwd="/home/alice/project-alpha")


@pytest.fixture(autouse=True)
def _pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    monkeypatch.setenv("HOME", "/home/alice")
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")


def _allowed(command: str) -> bool:
    return check_command_detailed(command, _CTX) is None


# ---- literal ----


@pytest.mark.parametrize(
    "word, literal",
    [
        ("'{print $1}'", True), ("plain", True), ('"quoted text"', True), ("-F:", True),
        ("{a,b}", False), ("*.txt", False), ("~/x", False), ("$X", False), ('$"text"', False),
        ("x$(date)", False), ("{}", True), ("-I{}", True), ("-I{,x}", False), ("-I{}{a,b}", False),
    ],
)
def test_is_literal(word: str, literal: bool) -> None:
    cmd = split_commands(f"echo {word}")[-1]
    assert is_literal(cmd.words[1]) is literal


# ---- the five confirmed false refusals ----


@pytest.mark.parametrize("command", [
    'CMD="ccst pdata add --project project-alpha --group notes --title x"; for i in 1 2 3; '
    "do $CMD; done; ccst pdata list --project project-alpha --limit 5",
    "awk '{print $1}' notes.txt | grep -c unlink",
    "grep -n \"os.remove\" src/foo.py | awk -F: '{print $1}'",
    'make test && git log --oneline | grep -i "rm "',
    "ssh host-alpha 'ls /var/log'; echo \"remember to rm the cache later\"",
])
def test_confirmed_false_refusals_are_allowed(command: str) -> None:
    assert _allowed(command)


# ---- read-only awk ----


@pytest.mark.parametrize("command", [
    "awk -v n=1 -F, '{print $n}' a.csv; echo rm",
    "gawk -vx=1 -- '{print x}' - notes.txt; echo unlink",
])
def test_read_only_awk_is_allowed(command: str) -> None:
    assert _allowed(command)


@pytest.mark.parametrize("command", [
    "awk 'BEGIN{system(\"rm x\")}'",
    "awk '{print | \"sh\"}' f; echo rm",
    "awk 'BEGIN{\"rm x\" | getline}'",
    "awk '{print > \"s.sh\"}' f; echo rm",
    "awk 'BEGIN{sys'\"tem\"'(\"rm x\")}'",
    "gawk '@load \"filefuncs\"; BEGIN{unlink(\"x\")}'",
    "awk -f prog.awk notes.txt; echo rm",
    "awk -fprog.awk f; echo rm",
    "gawk --file=prog.awk f; echo rm",
    "gawk --fi=prog.awk f; echo rm",
    "mawk -W exec prog.awk; echo rm",
    "gawk -e 'BEGIN{}' f; echo rm",
    "gawk -l filefuncs '{print}' f; echo rm",
    "awk -F -f prog.awk f; echo rm",
    "awk $'BEGIN{\\x73ystem(\"rm x\")}'",
    "awk \"$P\" f; echo rm",
    "awk -- -f prog.awk; echo rm",
    "awk '{print}' -f prog.awk; echo rm",
    "xargs awk '{print}'; echo rm",
    "awk 'BEGIN{f=\"x\"; @f(\"rm x\")}'",
    "awk 'BEGIN{print \"x\" |& \"sh\"}'; echo rm",
    "awk -vx=1 -W exec prog.awk; echo rm",
    "awk 'BEGIN{sys\\\ntem(\"x\")}' f; echo rm",
    # review
    "awk -F {:,'BEGIN{system(\"rm -rf /home/alice/project\")}'} '{print}' notes.txt",
    "awk * notes.txt; echo rm",
    "awk -F * notes.txt; echo rm",
    "awk -v x=* '{print}' f; echo rm",
    "awk $\"{print}\" f; echo rm",
])
def test_awk_running_code_or_unlisted_options_stays_blocked(command: str) -> None:
    assert not _allowed(command)


def test_read_only_awk_keeps_its_line_eligible_for_other_checks() -> None:
    # With no delete mention, an opaque awk was already allowed; this pins that awk is now
    # simply not opaque (the scratchpad allowance is tested with a real scratchpad elsewhere).
    scan = bash_hard_deny._scan_whole("awk '{print}' notes.txt")
    assert not scan.opaque
    assert bash_hard_deny._scan_whole("awk -f p.awk notes.txt").opaque


# ---- find and xargs in a read-only line ----


@pytest.mark.parametrize("command", [
    "find . -name '*.md' -print0 | xargs -0 stat -f '%z %N' | awk '{s+=$1} END {print s}'",
    "find . -type f -not -path './.git/*' | xargs -n 50 stat -f '%m %N' | sort -rn | awk '{print $2}' | head",
    "find src \\( -name '*.py' -o -name '*.sh' \\) | xargs -P4 -n1 wc -l | awk '{print $1}'",
    "grep -rl foo src | xargs wc -l | awk '{print $2}'",
    "ls | xargs -I{} stat -f '%z {}' {} | awk '{print $1}'",
    "awk '{print $1}' list.txt | xargs -n1 basename",
    "find . -name '*.py' | xargs du -k | sort -n | awk '{print $1, $2}'",
    "find . -name '*.py' | xargs grep -n 'os.remove' | awk -F: '{print $1}'",
    "make test; find . -name '*.log' | xargs tail -n 5; echo rm",
])
def test_a_listing_piped_through_read_only_programs_is_allowed(command: str) -> None:
    assert _allowed(command)


@pytest.mark.parametrize("command", [
    # find that deletes, runs a program or writes a file
    "find . -name x -delete | awk '{print}'",
    "find . -exec rm {} \\; | awk '{print}'",
    "find . -execdir sh -c 'rm x' \\; | awk '{print}'",
    "find . -ok rm {} \\; | awk '{print}'",
    "find . -name -print -delete | awk '{print}'",
    "find . -fprint s.sh | awk '{print}'; echo rm",
    "find . -fprintf Makefile 'x: ; rm x'; make x",
    "find . -newer | awk '{print}'; echo rm",
    # xargs running a program that can delete, write or run code
    "find . | xargs rm | awk '{print}'",
    "find . | xargs sh -c 'rm \"$@\"' | awk '{print}'",
    "find . | xargs env stat | awk '{print}'",
    "find . | xargs sort | awk '{print}'",
    "find . | xargs uniq | awk '{print}'",
    "find . | xargs tee | awk '{print}'",
    "find . | xargs git log | awk '{print}'",
    "find . | xargs make | awk '{print}'",
    "find . | xargs find | awk '{print}'",
    "find . | xargs xargs | awk '{print}'",
    "find . | xargs | awk '{print}'",
    # xargs options that change the program or read elsewhere
    "echo rm | xargs -I stat stat x | awk '{print}'",
    "echo rm | xargs -Istat stat x | awk '{print}'",
    "echo rm | xargs -I{} {} x | awk '{print}'",
    "echo rm | xargs -I | awk '{print}'",
    "echo x | xargs -n stat rm x | awk '{print}'",
    "echo x | xargs -J % stat % | awk '{print}'",
    "echo x | xargs -a names.txt stat | awk '{print}'",
    "echo x | xargs --arg-file=names.txt stat | awk '{print}'",
    "echo x | xargs $OPTS stat | awk '{print}'",
    # zsh's stat builtin setting a variable
    "stat -A path f; awk '{print}' f; echo rm",
    "stat -LH path f; awk '{print}' f; echo rm",
    # a runner's own words may not mention xargs
    "ssh host-alpha 'find . | xargs wc -l'",
    # after a pipe from a command held in a variable
    "CMD=ls; $CMD | find . -fprint s.txt",
    # the listing reaches code or a file
    "find . -name '*.sh' | xargs cat | sh",
    "find . | xargs cat > run.sh; awk '{print}' f; echo rm",
    "find . | xargs echo | make -f -; echo rm",
    "ssh host-alpha 'find . | xargs rm'",
])
def test_a_listing_that_can_delete_write_or_run_code_stays_blocked(command: str) -> None:
    assert not _allowed(command)


@pytest.mark.parametrize("primary", [
    "-exec sh x.sh {} \\;", "-exec sh x.sh {} +", "-execdir sh x.sh {} \\;", "-ok sh x.sh {} \\;", "-okdir sh x.sh {} \\;",
    "-delete", "-fprint s.txt", "-fprint0 s.txt", "-fprintf s.txt x", "-fls s.txt", "-unknown",
])
def test_a_find_that_does_more_than_list_is_not_read_only(primary: str) -> None:
    # Asked directly: in a whole line, another rule could refuse the command first and hide a gap here.
    assert not _find_ok(split_commands(f"find . -name x {primary}")[0].words[1:])
    assert _find_ok(split_commands("find . -name x -print")[0].words[1:])


# ---- runner in a read-only line ----


@pytest.mark.parametrize("command", [
    'if make test; then echo ok; else echo "rm failed"; fi',
    "make -j4 test 2>&1 | tail -n 20; echo rm",
    "cd /home/alice/project-alpha && make -C sub test; echo rm",
    "ssh -p 2222 -l alice host-alpha 'grep -c ERROR /var/log/app.log'; echo unlink",
    "make test >/dev/null; git status --short; echo rm",
])
def test_runner_in_read_only_line_is_allowed(command: str) -> None:
    assert _allowed(command)


@pytest.mark.parametrize("command", [
    "ssh host-alpha 'rm -rf x'",
    "echo 'x: ; rm -rf ~' > Makefile; make x",
    "git log -1 --format='x: ; rm -rf ~' --output=Makefile; make x",
    "echo \"rm -rf ~\" | make -f -",
    "make -f /dev/stdin <<< 'x: ; rm -rf ~'",
    "RM='rm -rf ~' make clean",
    "export RM='rm -rf ~'; make clean",
    "ssh -o ProxyCommand='sh -c x' host-alpha ls; echo rm",
    "ssh -F ./cfg host-alpha ls; echo rm",
    "ssh host-alpha 'ps ax -o args | grep \"r[m] -rf\" | sh'; echo \"rm -rf ~\"",
    "make test > Makefile.bak; echo rm",
    "make test; echo rm > notes.txt",
    "make test; sort -o out.txt in.txt; echo rm",
    "make test; sort --compress-program=x f; echo rm",
    "make test; uniq a b; echo rm",
    "make test; git -c core.pager=less log; echo rm",
    "make test; git grep -Oless x; echo rm",
    "make test; tee f < /dev/null; echo rm",
    "make test; printf -v X rm; echo rm",
    "make --eval='x:' x; echo rm",
    "make VAR=1 x; echo rm",
    "make x; echo \"$(date) rm\"",
    "make x; ( echo rm )",
    "GIT_PAGER=less git log | head; make x; echo rm",
    "ssh host-alpha 'python3 -c \"print(1)\"'; echo rm",
    "ssh -E log host-alpha ls; echo rm",
    "ssh -J jump host-alpha ls; echo rm",
    "ssh host-alpha; echo rm",
    "ls *(e:'true':); make x; echo rm",
    # review
    "echo 'x: ; rm x' | uniq {-,Makefile}; make x",
    "echo 'x: ; rm x' | sort {-o,Makefile}; make x",
    "ssh {host-alpha,-oProxyCommand=x} ls; echo rm",
    "ssh host-alpha -oProxyCommand=x ls; echo rm",
    "echo TEXT | { true; make shell; }; echo rm",
    "echo TEXT | if true; then make shell; fi; echo rm",
    "echo TEXT | while true; do make shell; done; echo rm",
    "{ true; make shell; } <<< 'rm x'",
    "{ true; make shell; } < f; echo rm",
    "MAKEFLAGS=-k; make test; echo rm",
    "make ~/x; echo rm",
])
def test_runner_line_that_can_feed_it_stays_blocked(command: str) -> None:
    assert not _allowed(command)


# ---- fixed command variable ----


@pytest.mark.parametrize("command", [
    'CMD="uv run pytest"; $CMD; echo done',
    "CMD=ls; $CMD | du -k notes.txt",
    "A=ls B=pwd; $A -la; ${B}",
])
def test_fixed_command_variable_is_allowed(command: str) -> None:
    assert _allowed(command)


def test_both_readings_of_the_value_are_produced() -> None:
    command = 'CMD="ccst pdata list"; for i in 1 2; do $CMD; done'
    rewrites = fixed_variable_rewrites(command, lambda _v: False)
    assert rewrites == (
        'CMD="ccst pdata list"; for i in 1 2; do ccst pdata list; done',
        "CMD=\"ccst pdata list\"; for i in 1 2; do 'ccst pdata list'; done",
    )


def test_use_site_spans_index_the_original() -> None:
    command = 'CMD="a b"; for i in 1; do $CMD; done; ${CMD} x'
    spans = [w.span for c in split_commands(command) for w in c.words if w.raw.startswith("$")]
    assert [command[s:e] for s, e in spans if s is not None] == ["$CMD", "${CMD}"]


@pytest.mark.parametrize("command", [
    'CMD="rm -rf build"; $CMD',
    "CMD=ls; printf -v \"C\"\"MD\" rm; $CMD -rf x",
    "CMD=ls; read C''MD <<< rm; $CMD -rf x",
    "CMD=ls; export C\\MD=rm; $CMD -rf x",
    "CMD=ls; eval \"C\"\"MD=rm\"; $CMD -rf x",
    "_=ls; echo rm; $_ -rf x",
    "REPLY=ls; read; $REPLY -rf x",
    '"CMD"=ls; $CMD -rf x',
    'CMD="ls;rm x"; $CMD',
    "CMD='l*'; $CMD; echo rm",
    "CMD=ls; source ./env.sh; $CMD; echo rm",
    'CMD=ls; "$CMD"; echo rm',
    "CMD=ls; unset CMD; $CMD rm -rf x",
    "CMD=ls; for CMD in rm; do $CMD -rf x; done",
    "CMD=ls; declare -n r=C\"MD\"; r=rm; $CMD -rf x",
    'CMD=ls; CMD+=" -rf x"; $CMD',
    'CMD=ls; X=C; Y=MD; eval "$X$Y=rm"; $CMD -rf x',
    "CMD=ls; if false; then CMD=rm; fi; $CMD -rf x",
    "CMD=ls; cd /x; $CMD; echo rm",
    "CMD=ls; : ${CMD:=rm}; $CMD -rf x",
    "CMD=ls; echo $[CMD=5]; $CMD; echo rm",
    "CMD=ls | true; $CMD; echo rm",
    "false && CMD=ls; $CMD; echo rm",
    "CMD=ls & $CMD; echo rm",
    "CMD=$(echo ls); $CMD; echo rm",
    'CMD="X=1 rm x"; $CMD',
    "CMD=read; $CMD x; echo rm",
    "CMD=bash; $CMD -c 'rm x'",
    "CMD=ssh; $CMD h ls; echo rm",
    'CMD=ls; $CMD "$f"; echo rm',
    'CMD="git -c core.pager=rm log"; $CMD',
    "CMD=ls; ls *(e:'CMD=rm':); $CMD -rf x",
    # review
    "CMD=rm_-rf_/home/alice/project; IFS=_; $CMD",
    "CMD=unlinkXnotes.txt; IFS=X; $CMD",
    "CMD=rm_x; for IFS in _; do $CMD; done",
    "IFS=_ CMD=rm_x; $CMD",
    "CMD=rm_x; IFS=_ true; $CMD",
    "CMD=A=./x; $CMD; echo rm",
    "CMD=ls; echo {a,b}; $CMD; echo rm",
    "CMD=ls; X=1; $CMD; echo rm",
])
def test_fixed_command_variable_hostile_cases_stay_blocked(command: str) -> None:
    assert not _allowed(command)


@pytest.mark.parametrize("command", [
    "CMD=sudo; $CMD whoami",
    'CMD="sudo ls"; for i in 1; do $CMD; done',
])
def test_sudo_in_a_variable_keeps_the_dynamic_word_refusal(command: str) -> None:
    # Rule 10's pattern misses sudo after `do`; the opacity test on the rewrite is the guard.
    denial = check_command_detailed(command, _CTX)
    assert denial is not None
    assert (denial.rule, denial.trigger) == ("delete-outside-allowed", ("dynamic-command-word",))


def test_rewritten_line_goes_through_every_rule() -> None:
    denial = check_command_detailed('CMD="git push origin :old"; $CMD', _CTX)
    assert denial is not None and denial.rule == "git-push-delete"


@pytest.mark.parametrize("args, remote", [
    ("host-alpha ls /var/log", "ls /var/log"),
    ("-p 2222 -lalice -q host-alpha uptime", "uptime"),
    ("host-alpha -oProxyCommand=x ls", None),
    ("host-alpha echo -oProxyCommand=x", None),
    ("-o BatchMode=yes host-alpha ls", None),
    ("host-alpha", None),
])
def test_ssh_whitelist_and_no_option_after_the_host(args: str, remote: str | None) -> None:
    (cmd,) = split_commands(f"ssh {args}")
    assert _ssh_remote_command(cmd.words[1:]) == remote


# ---- PR 232 code review (C1, C2, I1, I2, M1-M3): lines the shapes must not newly allow ----

_BSNL = "\\\n"  # a backslash followed by a newline


@pytest.mark.parametrize("command", [
    # C1: line continuation hides an expansion from the parser
    "awk $" + _BSNL + "'BEGIN{\\x73ystem(\"rm -rf /home/alice/x\")}'",
    "awk '{pr" + _BSNL + "int}' f; echo rm",
    "X=rm; CMD=ls; $CMD; $" + _BSNL + "X -rf /home/alice/x",
    # C1: carriage return and other control characters
    "awk '{print}' f\r; echo rm",
    "awk '{print}' f\x01; echo rm",
    "CMD=ls; $CMD; echo done\r",
    "make test\r; echo rm",
    # C2: zsh glob qualifiers run code
    "awk '{print}' /(e:'rm -rf /home/alice/x':)",
    "awk -F: '{print $1}' /etc/passwd /(e:'rm -rf /home/alice/x':)",
    "awk '{print}' f; echo /(e:'rm -rf /home/alice/x':)",
    "awk '{print}' f; echo x@(a|b); echo rm",
    # I1: awk output fed to something that runs it
    "awk 'BEGIN{print \"rm -rf /home/alice/x\"}' | xargs -0 sh -c",
    "awk 'BEGIN{printf \"%c%c -rf /home/alice/x\", 114, 109}' | xargs -0 sh -c",
    "awk 'BEGIN{print \"import shutil; shutil.rmtree(\\\"/home/alice/x\\\")\"}' | python3",
    "awk 'BEGIN{print \"x\"}' | python3 -; echo rm",
    "awk 'BEGIN{print \"x\"}' | node; echo rm",
    "awk 'BEGIN{print \"rm -rf /home/alice/x\"}' > /tmp/s1/a.sh; bash /tmp/s1/a.sh",
    "awk 'BEGIN{print \"x\"}' | crontab -; echo rm",
    "awk 'BEGIN{print \"x\"}' | git am; echo rm",
    "awk 'BEGIN{print \"x\"}' | tee f; echo rm",
    "awk '{print}' notes.txt > out.txt; echo rm",
    'CMD="printf x"; $CMD | python3',
    'CMD="ccst pdata list"; $CMD | python3',
    'CMD="ccst pdata list"; $CMD | xargs -0 sh -c',
    # I2: a fixed variable holding a sudo form behind an unknown wrapper
    'CMD="uv run sudo ls"; $CMD',
    'CMD="arch -arm64 sudo ls"; $CMD',
    'CMD="nice doas ls"; $CMD',
    # M1: a delete written in the use site's arguments
    "CMD=git; $CMD -c alias.st='!rm -rf ~' st",
    'CMD="uv run pytest"; $CMD; echo rm',
    # M2: ssh flags that forward credentials or the display
    "ssh -A host-alpha ls; echo rm",
    "ssh -K host-alpha ls; echo rm",
    "ssh -X host-alpha ls; echo rm",
    "ssh -Y host-alpha ls; echo rm",
    # M3: remote shells that are not POSIX
    "ssh host-alpha 'ls ^x'; echo rm",
    "ssh host-alpha 'ls %1'; echo rm",
    # read-only awk no longer reaches past a non-companion
    "find . -name '*.txt' -exec awk '{print}' {} \\; ; echo rm",
])
def test_code_review_lines_stay_blocked(command: str) -> None:
    assert not _allowed(command)
