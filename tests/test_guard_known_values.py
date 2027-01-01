"""Commands the guards once stopped by mistake, each next to the ones that must stay stopped."""
from __future__ import annotations

from pathlib import Path

import pytest

from hooks.bash_hard_deny import HookContext, check_command
from hooks.shell_actions import GATE_CONFIG, detect_command

_NOTES = "cat > notes.md <<'E'\nrm -rf project-alpha\nE\n"
# A harmless part that names a gate file, so that a path the gate cannot know needs a code.
_SEE = "grep -c x ~/.claude/settings.json; "
_WRITE = "echo {} > $D/settings.json"
_JOINED = 'echo {} > "$D.claude/settings.json"'


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A folder with a harmless script, and one below it whose script deletes."""
    (tmp_path / "check.sh").write_text("echo checked\n")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "b.sh").write_text("rm -rf project-alpha\n")
    return tmp_path


def _denied(command: str, cwd: Path) -> bool:
    return check_command(command, HookContext(cwd=str(cwd))) is not None


def _gate_config(command: str, cwd: Path) -> bool:
    return any(a.kind == GATE_CONFIG for a in detect_command(command, str(cwd), frozenset({"main"})))


@pytest.mark.parametrize("command", [
    "for h in *.sh; do printf 'not json' | ./$h; done",
    "for h in check.sh; do printf 'not json' | ./${h}; echo \"$h: $?\"; done",
    "python3 - <<'E'\nfrom pathlib import Path\np = Path('hooks/calendar-delete-list.sh')\np.write_text('x')\nE",
    "cat > out.txt <<'E'\nsee hooks/calendar-delete-list.sh and docs/rm-old.md\nE\nbash check.sh",
    "cat > out.txt <<'E'\nwords\nE\nfor s in $(ls -d skills/*/ | xargs -n1 basename); do bash check.sh \"$s\"; done",
    "for s in $(ls -d skills/*/ | xargs -n1 basename); do echo \"$s\"; done",
    "J=$(cat in.json)\necho \"$J\" | bash hooks/check-policy.sh",
    "ls tests/*.bats | xargs -n 6 -P 5 sh -c 'bats \"$@\" > out-$$.log' sh",
    "cat > notes.md <<'E'\nNever run rm -rf here.\nE\nbash check.sh",
    "cat > notes.md <<'E'\nNever run rm -rf here.\nE\nbash check.sh; wc -l notes.md",
])
def test_harmless_commands_are_not_refused(command: str, folder: Path) -> None:
    assert not _denied(command, folder)


@pytest.mark.parametrize("command", [
    "bash <<'E'\nfind . -delete\nE",
    "python3 - <<'E'\nimport os\nos.unlink('calendar-delete-list.sh')\nE",
    "for h in check.sh; do ./$h; done; echo rm old.md",
    "for h in check.sh; do ./$h; done; echo rm-old.md",
    "for h in check.sh; do ./$h; done; echo git push --delete origin x",
    "cat > out.txt <<'E'\nrm old.md\nE\nbash check.sh",
    "cat > out.txt <<'E'\nfind . -delete\nE\nbash check.sh",
    "cat > out.txt <<'E'\nls | xargs stat+x\nE\nbash check.sh",
    "ls | xargs rm -rf",
    "ls | xargs -n1 sh -c 'rm -rf \"$1\"' sh",
    "ssh host-alpha 'PATH=./bin:$PATH; export PATH; ls | xargs wc'",
    "ssh host-alpha 'bash rm-all.sh'",
    "X=rm; $X -rf project-alpha",
    "X=rm.md; $X:r -rf project-alpha",
    "for c in rm.md; do $c:r -rf project-alpha; done",
    "perl -e 'exec(\"find\",\"a\",substr(\"x-delete\",1))'",
    "for c in rm; do $c -rf project-alpha; done",
    "for c in rm; do /bin/$c -rf project-alpha; done",
])
def test_deletes_stay_refused(command: str, folder: Path) -> None:
    assert _denied(command, folder)


def test_the_mention_is_what_refuses_those_lines(folder: Path) -> None:
    assert not _denied("for h in check.sh; do ./$h; done; echo old.md", folder)


@pytest.mark.parametrize("command", [
    "cd scripts && for h in *.sh; do ./$h; done",
    "for h in scripts/b.sh; do ./$h; done",
    "for h in b.sh; do ./scripts/$h; done",
    "for h in *; do ./$h; done",
    "for h in missing.sh; do ./$h; done",
    "for h in *.sh; do h=../bin/rm; ./$h -rf project-alpha; done",
    "for h in *.sh; do read h; ./$h; done",
])
def test_a_loop_over_anything_but_scripts_here_stays_refused(command: str, folder: Path) -> None:
    assert _denied(command, folder)


def test_a_looped_script_is_read(folder: Path) -> None:
    command = "for h in *.sh; do ./$h; done"
    assert not _denied(command, folder)
    assert _denied(command, folder / "scripts")


@pytest.mark.parametrize("rest", [
    "bash notes.md", "bash < notes.md", ". ./notes.md", "mv notes.md x.sh; bash x.sh", "cat notes.md | bash",
    "bash $(ls *.md)", "F=notes.md; bash $F", "F=notes; bash $F.md", "bash *.md", "bash *", "bash check.sh notes.md",
    "python3 -c \"import runpy; runpy.run_path('notes.md')\"", "python3 -m doctest notes.md",
    "python3 -m pytest --doctest-glob='*.md'", "xargs -a notes.md env; bash check.sh",
    "ln notes.md run; bash check.sh", "bash <<'X'\nbash notes.md\nX",
])
def test_a_document_the_line_could_run_is_refused(rest: str, folder: Path) -> None:
    assert _denied(_NOTES + rest, folder)


@pytest.mark.parametrize("name", ["CMakeLists.txt", "a.txt", "x.sh"])
def test_only_markdown_is_a_document(name: str, folder: Path) -> None:
    assert _denied(f"cat > {name} <<'E'\nrm -rf project-alpha\nE\nbash check.sh", folder)


def test_a_document_that_is_a_link_to_a_script_is_refused(folder: Path) -> None:
    (folder / "notes.md").symlink_to("check.sh")
    assert _denied(_NOTES + "bash check.sh", folder)


@pytest.mark.parametrize("command", [
    "S=/tmp/abc; curl -sSL -o $S/hooks.md https://example.com/a; grep -n '.claude/settings' $S/hooks.md",
    "A=notes/x\ncat > $A/prompt.md <<'E'\nA rule: read it, but do not touch ~/.claude/settings.json or gate.db.\nE",
    "A=notes; B=$A/x; echo 'see ~/.claude/settings.json' > ${B}/prompt.md",
])
def test_writes_to_a_known_path_are_not_gate_changes(command: str, folder: Path) -> None:
    assert not _gate_config(command, folder)


@pytest.mark.parametrize("command", [
    "D=~/.claude; echo {} > $D/settings.json",
    "D=$HOME/.claude; echo {} > $D/settings.json",
    "A=~/.claude; B=$A; echo {} | tee $B/settings.json",
    "for n in notes settings; do echo {} > ~/.claude/$n.json; done",
    "D=~/.claude; cp x.json $D/settings.json",
    "D=~/.claude; cp settings.json $D",
    "D=x; unset D; rm -rf ~/.claude/hooks/$D",
    "D=x; unset D; echo {} > ~/.config/ccst/${D}gate-required.json",
    "D=~/.CLAUDE; echo {} > $D/settings.json",
])
def test_writes_to_the_gate_files_need_a_code(command: str, folder: Path) -> None:
    assert _gate_config(command, folder)


@pytest.mark.parametrize("command", [
    # The assignment does not reach the use.
    "D=x; unset D; " + _JOINED,
    "false && D=x; " + _JOINED,
    "if false; then D=x; fi; " + _JOINED,
    "(D=x); " + _JOINED,
    "D=x | cat; " + _JOINED,
    "D=x & " + _JOINED,
    "D=x true; " + _JOINED,
    _JOINED + "; D=x",
    "f() { D=x; }; " + _JOINED,
    "D=x; bash -c '" + _JOINED + "'",
    "D=x; env -i sh -c '" + _JOINED + "'",
    "D=x\nbash <<'E'\n" + _JOINED + "\nE",
    # Something else sets the variable.
    "D=notes; D=~/.claude; " + _WRITE,
    _SEE + "D=x; " + _WRITE,
    "D=x; " + _SEE + "read D; " + _WRITE,
    "D=x; " + _SEE + "builtin read D <<< ~/.claude; " + _WRITE,
    "D=x; N=D; " + _SEE + "read $N <<< ~/.claude; " + _WRITE,
    "D=x; " + _SEE + "builtin export D\\=~/.claude; " + _WRITE,
    "D=x; " + _SEE + "typeset -n R=D; R=~/.claude; " + _WRITE,
    "D=x; " + _SEE + "D\\\n=~/.claude; " + _WRITE,
    "D=x; " + _SEE + "D+=y; " + _WRITE,
    "D=x; " + _SEE + "printf -v D %s ~/.claude; " + _WRITE,
    "D=x; " + _SEE + ": ${D::=~/.claude}; " + _WRITE,
    "D=x; " + _SEE + "echo $((D=1)); " + _WRITE,
    "D=x; " + _SEE + "((D=1)); " + _WRITE,
    "D=x; " + _SEE + "exec {D}>f; " + _WRITE,
    "D=x; " + _SEE + "for E D in a ~/.claude; do " + _WRITE + "; done",
    "D=x; " + _SEE + "\\. ./env; " + _WRITE,
    "D=x; " + _SEE + "'source' ./env; " + _WRITE,
    "D=x; " + _SEE + "\\eval \"$X\"; " + _WRITE,
    "REPLY=x; " + _SEE + "read <<< ~/.claude; echo {} > $REPLY/settings.json",
    "HOME=notes; " + _SEE + "echo {} > $HOME/a",
    # The shell or the file system changes the path.
    "D=~/.claude/notes.md; " + _SEE + "echo {} > $D:h/settings.json",
    "declare -l D=.CLAUDE; " + _SEE + "echo {} > ~/$D/settings.json",
    "D='.claude/settings.json b'; rm $D",
    "IFS=:; D='a:.claude/settings.json:b'; rm $D",
    "D=(x ~/.claude/settings.json); rm $D",
    "D=lnk; " + _SEE + "ln -s ~/.claude $D; " + _WRITE,
    "hash -d c=~/.claude/hooks; D=~c; echo {} > $D/a.py",
    "F=settings.json; " + _SEE + "cd ~/.claude; echo {} > $F",
    "D=notes; unset D; echo {} > ${D:-~/.claude}/settings.json",
])
def test_a_path_that_is_not_certain_needs_a_code(command: str, folder: Path) -> None:
    assert _gate_config(command, folder)


def test_a_link_to_the_gate_folder_needs_a_code(folder: Path) -> None:
    (folder / ".claude").mkdir()
    (folder / "lnk").symlink_to(".claude")
    assert _gate_config("echo {} > lnk/settings.json", folder)
    assert _gate_config("D=lnk; echo {} > $D/settings.json", folder)


@pytest.mark.parametrize("body", [
    "curl -s https://example.com/a -o $h; ./$h", "cat /tmp/a > $h; ./$h", "cp /tmp/a $h; ./$h", "mv /tmp/a $h; ./$h",
    "echo x | tee $h; ./$h", "sed -i s/a/b/ $h; ./$h", "python3 gen.py $h; ./$h", "/bin/ln -sf scripts/b.sh $h; ./$h",
    "env -C scripts ./$h", "echo x > $h; ./$h", "echo x > check.sh; ./$h", "git checkout -q x; ./$h",
    "echo \"$(cp /tmp/a $h)\"; ./$h", "./$h \"$(cp /tmp/a $h)\"",
    "echo 'echo hi' >&$h; ./$h", "./$h >&$h", "./$h >&check.sh",
])
def test_a_loop_that_could_change_its_scripts_stays_refused(body: str, folder: Path) -> None:
    assert _denied(f"for h in check.sh; do {body}; done", folder)


def test_a_script_name_that_the_shell_would_split_stays_refused(folder: Path) -> None:
    (folder / "s a.sh").write_text("echo x\n")
    assert _denied("for h in s*.sh; do ./$h; done", folder)


@pytest.mark.parametrize("line", [
    _NOTES + "bash check.sh *", _NOTES + "bash check.sh note*", _NOTES + 'bash check.sh "$(ls -t | head -1)"',
    _NOTES + "sed -f no* x; bash check.sh", _NOTES + "node -e \"require('child_process').execSync('bash n*')\"",
    _NOTES + "cat notes.md > conf; bash check.sh conf", _NOTES + "echo $(bash n*)", _NOTES + "echo `bash n*`",
    _NOTES + "cat notes.md >&conf; bash check.sh conf", _NOTES + "bash check.sh .", _NOTES + "bash check.sh ./",
    "cat > docs/notes.md <<'E'\nrm -rf project-alpha\nE\nbash check.sh docs",
    "cat > docs/notes.md <<'E'\nrm -rf project-alpha\nE\ncp -r docs b; bash check.sh b",
    "cat > CMakeLists.txt <<'E'\nexecute_process(COMMAND sh rm-all.sh)\nE\nbash check.sh",
    "cat <<'E' | tee x.py\nsubprocess.run(['rm.md'[:2],'-rf','a'])\nE\nbash check.sh x.py",
    "cd scripts && " + _NOTES + "bash b.sh",
    "D=scripts; cat > $D/notes.md <<'E'\nrm -rf project-alpha\nE\nbash check.sh",
    "cat > x.py <<'E'\nimport subprocess\nsubprocess.run(['rm.md'[:2],'-rf','a'])\nE\nbash check.sh x.py",
    "cat > x.sh <<'E'\nbash rm-all.sh\nE\nbash check.sh x.sh",
])
def test_a_document_that_could_reach_a_program_is_refused(line: str, folder: Path) -> None:
    assert _denied(line, folder)


@pytest.mark.parametrize("command", [
    "D=x; N=D; " + _SEE + "printf -v $N %s ~/.claude; " + _WRITE,
    "D=x; N=D; " + _SEE + "print -v $N ~/.claude; " + _WRITE,
    "D=x; N=D; " + _SEE + "echo ${(P)N::=~/.claude}; " + _WRITE,
    "D=x; N=D; " + _SEE + "echo ${!N:=~/.claude}; " + _WRITE,
    "D=x; N=D; " + _SEE + "strftime -s $N ~/.claude 0; " + _WRITE,
    "D=x; N=D; C=read; " + _SEE + "$C $N <<< ~/.claude; " + _WRITE,
    "D=x; C=.; " + _SEE + "$C ./env; " + _WRITE,
    "D=x; N=D; C=unset; " + _SEE + "$C $N; " + _JOINED,
    "D=x; " + _SEE + "{.,./env}; " + _WRITE,
    "F=settings.json; C=cd; " + _SEE + "$C ~/.claude; echo {} > $F",
    "F=settings.json; " + _SEE + "echo {} | env -C ~/.claude tee $F",
    "F=settings.json; " + _SEE + "find ~/.claude/a -execdir tee $F ';'",
    "D=lnk; " + _SEE + "/bin/ln -s ~/.claude $D; " + _WRITE,
    "D=lnk; " + _SEE + "cp -s ~/.claude $D; " + _WRITE,
    "D=lnk; O=-s; " + _SEE + "cp $O ~/.claude $D; " + _WRITE,
    "A=; D=lnk; " + _SEE + "cp $A-s ~/.claude $D; " + _WRITE,
    "D=lnk; " + _SEE + "cp $OPTIONS ~/.claude $D; " + _WRITE,
    "D=lnk; " + _SEE + "sqlite3 a.db <<'E'\n.system ln -s ~/.claude lnk\nE\n" + _WRITE,
    "D=lnk; " + _SEE + "sqlite3 a.db '.system ln -s ~/.claude lnk'; " + _WRITE,
    "D=lnk; " + _SEE + "echo .system ln -s ~/.claude lnk | sqlite3 a.db; " + _WRITE,
    "D=lnk; " + _SEE + "sqlite3 a.db \"select writefile('lnk', '.claude', 40960)\"; " + _WRITE,
    "D=lnk; " + _SEE + "sed '1e ln -s ~/.claude lnk' a; " + _WRITE,
    "D=lnk; " + _SEE + "sed 's/a/b/e' a; " + _WRITE,
    "D=lnk; " + _SEE + "awk 'BEGIN{system(\"ln -s .claude lnk\")}'; " + _WRITE,
    "DIRSTACK=x; " + _SEE + "echo {} > $DIRSTACK/settings.json",
    "path=./bin; D=lnk; " + _SEE + "ls; " + _WRITE,
    "D=$(echo ~/.claude); rm -rf $D",
    "for d in a ~/.claude; do python3 x.py; mv $d old; done",
    "D=x; " + _SEE + "cat > x.sh <<'E'\n" + _JOINED + "\nE\nbash x.sh",
    "D=x; " + _SEE + "cat <<E\n${D:=~/.claude}\nE\n" + _WRITE,
    "for d in messages gate; do sqlite3 ~/.local/share/claude/$d.db 'delete from a'; done",
    "for d in notes hooks; do echo x > ~/.claude/$d/a.py; done",
    "echo x > ~/.claude/$D/a.py",
    "echo x > ~/.claude/$N.json",
    "S=$(mktemp -d); S=~/.claude; echo {} > $S/settings.json",
    "F=$(echo settings.json); echo {} > .claude/$F",
    "D=~/.claude; cp -p a/settings.json $D",
    "D=~/.claude; git status; mv $D old",
    "D=~/.claude/; git status; rm -rf \"$D\"",
])
def test_only_plain_commands_keep_a_value_known(command: str, folder: Path) -> None:
    assert _gate_config(command, folder)


@pytest.mark.parametrize("command", [
    "for d in messages sessions; do sqlite3 ~/.local/share/claude/$d.db 'select 1'; done",
    "for n in a b; do echo x > ~/.claude/$n.md; done",
    "D=$(date +%F); mv a.md $D.md; ls ~/.claude",
    "F=$(ls | head -1); mv $F ~/.claude/skills/",
    "T=$(mktemp); ls ~/.claude > $T; wc -l $T; rm $T",
    "T=$(mktemp); find ~/.claude -name '*.md' > \"$T\"; wc -l \"$T\"; rm -f \"$T\"",
    "for f in $(ls *.bak); do rm $f; done; ls ~/.claude",
    "git -C ~/.claude status; rm -f \"$OUT\"",
    "for f in *.txt; do mv $f ${f%.txt}.md; done; ls .claude",
    "ls ~/.claude; cp $F \"$OUT\"",
    "D=~/notes; python3 x.py; cp *.md $D; ls ~/.claude",
    "for d in messages sessions; do sqlite3 ~/.local/share/claude/$d.db 'select 1' | sed s/a/b/; done",
    "for d in messages sessions; do echo \"== $d\"; sqlite3 ~/.local/share/claude/$d.db .tables | awk '{print $1}'; done",
    "D=$(date +%F); cp a.md ~/.claude/$D.md",
    "for f in a b; do cp $f ~/.config/git/$f; done",
    "N=$(date +%s); echo x > ~/.local/share/claude/$N.log",
    "S=$(mktemp -d); ls ~/.claude/skills > $S/hooks/list.txt",
    "S=\"$(mktemp -d)\"; cat ~/.claude/keybindings.json > \"$S/settings.json\"",
])
def test_everyday_writes_beside_the_gate_files_need_no_code(command: str, folder: Path) -> None:
    assert not _gate_config(command, folder)
