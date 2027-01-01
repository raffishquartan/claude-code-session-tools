"""Commands the guards once stopped by mistake, each next to the ones that must stay stopped."""
from __future__ import annotations

from pathlib import Path

import pytest

from hooks.bash_hard_deny import HookContext, check_command
from hooks.shell_actions import GATE_CONFIG, detect_command

_NOTES = "cat > notes.md <<'E'\nrm -rf project-alpha\nE\n"


def _denied(command: str, cwd: Path) -> bool:
    return check_command(command, HookContext(cwd=str(cwd))) is not None


def _gate_config(command: str, cwd: Path) -> bool:
    return any(a.kind == GATE_CONFIG for a in detect_command(command, str(cwd), frozenset({"main"})))


@pytest.mark.parametrize("command", [
    "for h in *.sh; do printf 'not json' | ./$h; done",
    "python3 - <<'E'\nfrom pathlib import Path\np = Path('hooks/calendar-delete-list.sh')\np.write_text('x')\nE",
    "python3 - <<'E'\nprint(open('docs/rm-old.md').read(), 'unlink.py')\nE",
    "for s in $(ls -d skills/*/ | xargs -n1 basename); do echo \"$s\"; done",
    "J=$(cat in.json)\necho \"$J\" | bash hooks/check-policy.sh",
    "ls tests/*.bats | xargs -n 6 -P 5 sh -c 'bats \"$@\" > out-$$.log' sh",
    "ssh host-alpha 'find . | xargs wc -l'",
    "cat > notes.md <<'E'\nNever run rm -rf here.\nE\nbash check.sh",
])
def test_harmless_commands_are_not_refused(command: str, tmp_path: Path) -> None:
    assert not _denied(command, tmp_path)


@pytest.mark.parametrize("command", [
    "bash <<'E'\nfind . -delete\nE",
    "python3 - <<'E'\nimport os\nos.unlink('calendar-delete-list.sh')\nE",
    "eval \"$X\"; echo rm old.md",
    "eval \"$X\"; echo git push --delete origin x",
    "ls | xargs rm -rf",
    "ls | xargs -n1 sh -c 'rm -rf \"$1\"' sh",
    "eval \"$X\"; ls | xargs ./basename",
    "eval \"$X\"; ls | xargs -I stat stat x",
    "X=rm; $X -rf project-alpha",
    "for c in rm; do $c -rf project-alpha; done",
    "for c in rm; do /bin/$c -rf project-alpha; done",
    "for h in *; do printf 'rm x' | ./$h; done",
    _NOTES + "bash notes.md",
    _NOTES + "bash < notes.md",
    _NOTES + ". ./notes.md",
    _NOTES + "mv notes.md x.sh; bash x.sh",
    _NOTES + "cat notes.md | bash",
    _NOTES + "bash $(ls *.md)",
    _NOTES + "F=notes.md; bash $F",
    _NOTES + "bash *.md",
    "cat > notes.md <<'E' | bash\nrm -rf project-alpha\nE",
])
def test_deletes_stay_refused(command: str, tmp_path: Path) -> None:
    assert _denied(command, tmp_path)


@pytest.mark.parametrize("command", [
    "S=/tmp/abc; curl -sSL -o $S/hooks.md https://example.com/a; grep -n '.claude/settings' $S/hooks.md",
    "A=notes/x\ncat > $A/prompt.md <<'E'\nDo not touch ~/.claude/settings.json or gate.db.\nE",
    "A=notes; B=$A/x; echo 'see ~/.claude/settings.json' > $B/prompt.md",
    "for n in a b; do echo 'see ~/.claude/settings.json' > notes/$n.md; done",
])
def test_writes_to_a_known_path_are_not_gate_changes(command: str, tmp_path: Path) -> None:
    assert not _gate_config(command, tmp_path)


@pytest.mark.parametrize("command", [
    "D=~/.claude; echo {} > $D/settings.json",
    "D=$HOME/.claude; echo {} > $D/settings.json",
    "A=~/.claude; B=$A; echo {} | tee $B/settings.json",
    "for n in notes settings; do echo {} > ~/.claude/$n.json; done",
    "D=~/.claude; cp x.json $D/settings.json",
    "D=notes; D=~/.claude; echo {} > $D/settings.json",
    "D=notes; read D; echo '~/.claude/settings.json' > $D/a",
    "D=notes; eval \"$X\"; echo '~/.claude/settings.json' > $D/a",
    "D=notes; . ./env; echo '~/.claude/settings.json' > $D/a",
    "HOME=notes; echo '~/.claude/settings.json' > $HOME/a",
    "D=notes; printf -v D %s ~/.claude; echo {} > $D/settings.json",
    "D=notes; unset D; echo {} > ${D:-~/.claude}/settings.json",
    "D=notes; declare D+=x; echo '~/.claude/settings.json' > $D/a",
])
def test_writes_to_the_gate_files_or_an_unknown_path_need_a_code(command: str, tmp_path: Path) -> None:
    assert _gate_config(command, tmp_path)
