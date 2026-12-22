"""bash-hard-deny names the rule and the kind of trigger behind every refusal.

Commands are only ever passed to ``check_command_detailed`` as strings; none is run.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import (
    HookContext,
    check_command,
    check_command_detailed,
    shared_tmp_root,
)

# Like a real payload: the shared /tmp is always an allowed delete root.
_CTX = HookContext(cwd="/home/alice/project-alpha", shared_tmp=shared_tmp_root())


@pytest.fixture(autouse=True)
def _no_network_no_fires_access(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")


def _denial(command: str) -> bash_hard_deny.Denial:
    denial = check_command_detailed(command, _CTX)
    assert denial is not None, f"expected a refusal for {command!r}"
    return denial


@pytest.mark.parametrize(
    "command, rule, trigger",
    [
        ("ssh host-alpha 'rm -rf x'", "delete-opaque", ("opaque-runner:ssh", "mention:rm")),
        (
            "awk -f prog.awk notes.txt | grep -c unlink",
            "delete-opaque",
            ("opaque-runner:awk", "mention:unlink"),
        ),
        ("X='rm x'; eval \"$X\"", "delete-opaque", ("dynamic-eval", "dynamic-command-word", "mention:rm")),
        ("echo 'rm x' | bash", "delete-opaque", ("shell-reads-stdin", "mention:rm")),
        ("rm x \"unterminated", "delete-opaque", ("unparseable", "mention:rm")),
        ("rm -rf build", "delete-outside-allowed", ("target-outside-allowed",)),
        ("ls | xargs rm", "delete-outside-allowed", ("xargs-targets",)),
        ("rmdir -p a/b", "delete-outside-allowed", ("rmdir-parents",)),
        ("find -L . -delete", "delete-outside-allowed", ("find-follows-symlinks",)),
        ("$SECRET_TOKEN_VALUE_123 -rf x", "delete-outside-allowed", ("dynamic-command-word",)),
        (
            "/opt/x/bin/r* -rf /home/alice/project-alpha",
            "delete-outside-allowed",
            ("dynamic-command-word",),
        ),
        ("python3 -c \"import os; os.remove('/home/alice/x')\"", "inline-delete", ()),
        ("mv notes.txt /tmp/", "delete-by-move", ()),
        (
            "python3 -c \"import shutil; shutil.move('/home/alice/a', '/tmp/a')\"",
            "inline-delete-by-move",
            (),
        ),
        (
            "python3 <<'EOF'\nimport os\nos.remove(\"/home/alice/x\")\nEOF",
            "heredoc",
            ("delete",),
        ),
        ("gh api -X DELETE repos/o/r/git/refs/heads/x", "gh-api-delete", ()),
        ("gh release delete v1 --yes", "gh-release-delete", ()),
        ("curl -X POST https://example.com/api", "curl-mutation", ()),
        ("curl https://example.com/api -d x=1", "curl-data", ()),
        ("sudo ls", "sudo", ("privilege:sudo",)),
        ("opentabs tool call plugin_mark_reviewed x", "opentabs-self-approval", ()),
        ("sqlite3 ~/.local/share/claude/telemetry.db 'select 1'", "telemetry-read", ()),
        ("git branch -D feature-x", "git-branch-force-delete", ()),
        ("git push origin :old-branch", "git-push-delete", ()),
    ],
)
def test_rule_and_trigger(command: str, rule: str, trigger: tuple[str, ...]) -> None:
    denial = _denial(command)
    assert denial.rule == rule
    assert denial.trigger == trigger
    assert rule in bash_hard_deny.RULES


def test_script_file_rule(tmp_path: Path) -> None:
    script = tmp_path / "s.sh"
    script.write_text("rm -rf /home/alice/project-alpha\n", encoding="utf-8")
    denial = _denial(f"bash {script}")
    assert (denial.rule, denial.trigger) == ("script-file", ("delete",))


def test_message_ends_with_rule_line() -> None:
    assert check_command("sudo ls", _CTX).endswith("\nbash-hard-deny rule: sudo (privilege:sudo)")  # type: ignore[union-attr]
    message = check_command("ssh host-alpha 'rm -rf x'", _CTX)
    assert message is not None
    assert message.endswith(
        "\nbash-hard-deny rule: delete-opaque (opaque-runner:ssh, mention:rm)"
    )


def test_message_keeps_its_existing_prose() -> None:
    message = check_command("sudo ls", _CTX)
    assert message is not None
    assert message.startswith("BLOCKED: Command contains sudo.")


@pytest.mark.parametrize(
    "command, forbidden",
    [
        ("$SECRET_TOKEN_VALUE_123 -rf x", "SECRET"),
        ("/opt/x/bin/r* -rf /home/alice/project-alpha", "/opt"),
        ("rm -rf /home/alice/project-alpha/notes", "alice"),
    ],
)
def test_trigger_holds_no_command_text(command: str, forbidden: str) -> None:
    denial = _denial(command)
    assert all(forbidden not in t for t in denial.trigger)
    assert forbidden not in denial.detail


def test_detail_format_and_cap() -> None:
    denial = _denial("ssh host-alpha 'rm -rf x'")
    assert denial.detail == "trigger=opaque-runner:ssh,mention:rm"
    many = _denial("f() { :; }; (( 1 )); ssh h; trap t EXIT; eval \"$x\"; echo rm")
    assert many.detail.count(",") <= 4
    assert len(many.detail) <= 200


def test_allowed_command_has_no_denial() -> None:
    assert check_command_detailed("ls -la", _CTX) is None
