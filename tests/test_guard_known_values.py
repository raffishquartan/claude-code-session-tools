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
    "eval \"$X\"; echo rm old.md",
    "eval \"$X\"; echo rm-old.md",
    "eval \"$X\"; echo git push --delete origin x",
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
