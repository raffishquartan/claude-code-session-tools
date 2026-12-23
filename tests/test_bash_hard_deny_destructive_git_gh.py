"""bash-hard-deny: gh deletes, forced pushes, forced worktree removals and stash clears (change
refuse-destructive-git-and-gh). Every string is only analysed, never run."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, _detect_git_deletion, check_command_detailed
from hooks.hard_deny_git import FORCE_PUSH, STASH_CLEAR, GitDeletion, forced_worktree_remove

_CTX = HookContext(cwd="/home/alice/project-alpha", shared_tmp=bash_hard_deny.shared_tmp_root())


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")


def _rule(command: str, ctx: HookContext = _CTX) -> str | None:
    denial = check_command_detailed(command, ctx)
    return None if denial is None else denial.rule


# ---- gh ----

@pytest.mark.parametrize("command, rule", [
    ("gh secret delete X", "gh-secret-delete"),
    ("gh secret remove X", "gh-secret-delete"),
    ("gh -R a/b secret delete X --env prod", "gh-secret-delete"),
    ("gh secret 'delete' X --org acme", "gh-secret-delete"),
    ("cat names | xargs -n1 gh secret delete", "gh-secret-delete"),
    ("bash -c 'gh secret remove X'", "gh-secret-delete"),
    ("gh variable delete X", "gh-variable-delete"),
    ("gh variable -R a/b remove X", "gh-variable-delete"),
    ("echo $(gh variable delete X)", "gh-variable-delete"),
    ("gh issue delete 1 --yes", "gh-issue-delete"),
    ("timeout 5 gh issue delete 1", "gh-issue-delete"),
    ("sqlite3 a.db '.shell gh issue delete 1'", "gh-issue-delete"),
    ("bash <<'EOF'\ngh secret delete X\nEOF", "heredoc"),
    ("bash <<'EOF'\ngh issue delete 1\nEOF", "heredoc"),
    ("gh secret delete X \"unterminated", "gh-api-delete"),
])
def test_a_gh_delete_is_refused(command: str, rule: str) -> None:
    assert _rule(command) == rule


@pytest.mark.parametrize("command", [
    "gh api graphql -f query='mutation { deleteIssue(input: {issueId: \"I_1\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation($id: ID!) { deleteRef(input: {refId: $id}) { clientMutationId } }' -f id=R_1",
    "gh api graphql -F query='mutation Tidy { gone: deleteLabel(input: {id: \"L\"}) { clientMutationId } }'",
    "gh api graphql --raw-field query='mutation{deleteProjectV2Item(input:{}){deletedItemId}}'",
    "gh api graphql --field=query='mutation{deleteRef(input:{}){clientMutationId}}'",
    "gh api -f query='mutation{deleteRef(input:{}){clientMutationId}}' graphql",
    "gh api graphql -f query='mutation {\n  # tidy\n  deleteRef\n  (input: {}) { clientMutationId }\n}'",
    "gh api graphql -f query='mutation{addStar(input:{}){x} deleteRef(input:{}){clientMutationId}}'",
    "gh api graphql -f query=\"mutation { deleteRef(input: {refId: \\\"$ID\\\"}) { clientMutationId } }\"",
    "gh api graphql -f query=\"$(cat <<'EOF'\nmutation { deleteRef(input: {refId: \"R\"}) { clientMutationId } }\nEOF\n)\"",
    "Q='mutation{deleteRef(input:{}){clientMutationId}}'; gh api graphql -f query=\"$Q\"",
    "gh api graphql -F query=@- <<'EOF'\nmutation { deleteRef(input: {refId: \"R\"}) { clientMutationId } }\nEOF",
    "gh api graphql --input - <<'EOF'\n{\"query\": \"mutation { deleteRef(input: {}) { clientMutationId } }\"}\nEOF",
    "echo '{\"query\": \"mutation { deleteRef(input: {}) { clientMutationId } }\"}' | gh api graphql --input -",
    "sh -c \"gh api graphql -f query='mutation{deleteRef(input:{}){clientMutationId}}'\"",
])
def test_a_graphql_delete_is_refused(command: str) -> None:
    assert _rule(command) == "gh-graphql-delete"


@pytest.mark.parametrize("command", [
    "gh secret list", "gh secret set delete", "gh secret delete --help", "gh variable get X", "gh variable set remove -b x",
    "gh issue close 1", "gh issue create -t 'gh issue delete'", "gh issue list --search delete", "gh help secret delete",
    "gh label delete x", "gh cache delete 1", "gh run delete 1", "gh pr merge 1 --squash --delete-branch",
    "echo gh secret delete X", "grep -rn 'gh secret delete' docs", "git commit -m 'refuse gh issue delete'",
    "gh api graphql -f query='query { viewer { login } }'",
    "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I_1\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { addComment(input: {body: \"call deleteRef(x)\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation deleteOld($id: ID!) { closeIssue(input: {issueId: $id}) { clientMutationId } }'",
    "gh api graphql -f query='mutation($deleteId: ID!) { closeIssue(input: {issueId: $deleteId}) { clientMutationId } }'",
    "gh api graphql -f query='{ repository(owner: \"a\", name: \"b\") { deleteBranchOnMerge } }'",
    "gh api graphql --input - <<'EOF'\n{\"query\": \"query { viewer { login } }\", \"note\": \"mutation deleteRef(\"}\nEOF",
    "gh api -X POST repos/a/b/issues -f title='mutation { deleteRef(x) }'",
])
def test_other_gh_commands_are_allowed(command: str) -> None:
    assert _rule(command) is None


_COMMENT = "addComment(input: {subjectId: \"x\", body: BODY}) {x}"
_DELETE = "deleteRef(input: {refId: \"R\"}) {x}"


def _query(document: str) -> str:
    return f"gh api graphql -f query='mutation {{ {document} }}'"


def _heredoc_query(document: str) -> str:
    return f"gh api graphql -f query=\"$(cat <<'EOF'\nmutation {{ {document} }}\nEOF\n)\""


@pytest.mark.parametrize("wrap", [_query, _heredoc_query])
@pytest.mark.parametrize("document", [
    _COMMENT.replace("BODY", '"""calls deleteRef(x)"""'), _COMMENT.replace("BODY", '"""a "quoted" deleteRef(x)\nand # more"""'),
    'addLabels(input: {names: ["a", "deleteRef(x)"]}) {x}', 'addLabels(input: {names: ["deleteRef(x)"]}) {x}',
    "closeIssue(input: {}) {x} # deleteRef(x)",
])
def test_a_delete_named_in_a_graphql_string_is_allowed(document: str, wrap: Callable[[str], str]) -> None:
    assert _rule(wrap(document)) is None


@pytest.mark.parametrize("wrap", [_query, _heredoc_query])
@pytest.mark.parametrize("document", [
    f"{_COMMENT} {_DELETE}".replace("BODY", '"""see #1"""'), f"{_COMMENT} {_DELETE}".replace("BODY", '""'),
    f"{_COMMENT} {_DELETE}".replace("BODY", '"see #1"'), f"{_COMMENT} {_DELETE}".replace("BODY", '"""say "hi" #1"""'),
    f'closeIssue(input: {{ids: ["b # c"]}}) {{x}} {_DELETE}', f'closeIssue(input: {{ids: ["a", "b # c"]}}) {{x}} {_DELETE}',
])
def test_a_delete_after_a_graphql_string_is_refused(document: str, wrap: Callable[[str], str]) -> None:
    assert _rule(wrap(document)) == "gh-graphql-delete"


_ADD = "gh api graphql -f query='mutation($b: String!) { addComment(input: {body: $b}) {x} }'"
_TEXT = "The mutation check now sees deleteRef(x)"


@pytest.mark.parametrize("command", [
    f"{_ADD} -f b=\"$(cat <<'EOF'\n{_TEXT}\nEOF\n)\"", f"{_ADD} --raw-field b=\"$(cat <<'EOF'\n{_TEXT}\nEOF\n)\"",
    f"{_ADD} -F b=@- <<'EOF'\n{_TEXT}\nEOF", f"echo '{_TEXT}' | {_ADD} -F b=@-", f"{_ADD} -f b='{_TEXT}'",
    f"{_ADD} -f subquery=\"$(printf '%s' '{_TEXT}')\"",
])
def test_the_text_of_another_graphql_field_is_not_the_query(command: str) -> None:
    assert _rule(command) is None


@pytest.mark.parametrize("command", [
    f"gh api graphql -fquery=\"$(cat <<'EOF'\nmutation {{ {_DELETE} }}\nEOF\n)\"",
    f"gh api graphql -f \"query=$(cat <<'EOF'\nmutation {{ {_DELETE} }}\nEOF\n)\"",
    f"gh api graphql --raw-field=query=\"$(cat <<'EOF'\nmutation {{ {_DELETE} }}\nEOF\n)\"",
    "gh api graphql -f query=\"$(echo \"mutation { deleteRef(input: {}) {x} }\")\"",
    f"gh api graphql -f query=\"$(cat)\" <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    f"gh api graphql --field query=@- -f b=c <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    "gh api graphql --input=- <<'EOF'\n{\"query\": \"mutation { deleteRef(input: {}) {x} }\"}\nEOF",
    f"gh api graphql -F query=@/dev/stdin <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    f"echo 'mutation {{ deleteRef(input: {{}}) {{x}} }}' | gh api graphql -F query=@/dev/fd/0",
    f"gh api graphql -f query=\"$(cat /dev/stdin)\" <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    f"gh api graphql -f query=\"$(</dev/stdin)\" <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    f"gh api graphql -f query=\"`cat`\" <<'EOF'\nmutation {{ {_DELETE} }}\nEOF",
    "gh api graphql --input /dev/stdin <<'EOF'\n{\"query\": \"mutation { deleteRef(input: {}) {x} }\"}\nEOF",
    "gh api graphql --input /dev/fd/0 <<'EOF'\n{\"query\": \"mutation { deleteRef(input: {}) {x} }\"}\nEOF",
    "echo \"{\\\"query\\\": \\\"mutation { deleteRef(input: {refId: \\\\\\\"$ID\\\\\\\"}) {x} }\\\"}\" | gh api graphql --input -",
    "gh api graphql --input - <<EOF\n{\"query\": \"mutation(\\$id: ID!) { deleteRef(input: {refId: \\$id}) {x} }\"}\nEOF",
])
def test_the_query_is_read_wherever_it_is_spelled_out(command: str) -> None:
    assert _rule(command) == "gh-graphql-delete"


# ---- Forced pushes ----

@pytest.mark.parametrize("command", [
    "git push --force", "git push -f", "git push origin main --force", "git push -uf origin x", "git push -fu origin x",
    "git push origin +main", "git push origin +a:b", "git push origin \"+$BRANCH\"", "git push origin {+a,+b}",
    "git push --force-with-lease --force origin x", "git push --force-with-lease origin +x", "git push -o ci.skip -f",
    "git push origin -- +x", "git push --force --tags", "git -C /srv/r push -f", "git -c a.b=c push --force",
    "git -c remote.origin.push=+refs/heads/x push", "git send-pack --force origin x", "git send-pack origin +a:b",
    "git-push -f", "/usr/bin/git push -f", "bash -c 'git push -f'", "echo $(git push --force)", "(git push -f)",
    "timeout 60 git push --force", "cd r && git push -f", "git commit -qm x; git push -f", "env A=b git push -f",
    "git submodule foreach 'git push -f'", "git submodule foreach git push --force", "git -c alias.p='!git push -f' p",
    "sqlite3 a.db '.shell git push -f'", "bash <<'EOF'\ngit push --force\nEOF", "make x; git push --force", "f() { git push -f; }; f",
    "find . -name .git -execdir git push -f \\;",
    "python3 -c \"import subprocess; subprocess.run(['git', 'push', '--force'])\"",
])
def test_a_forced_push_is_refused(command: str) -> None:
    assert _rule(command) == "git-push-force"


@pytest.mark.parametrize("command", [
    "git push", "git push -u origin feat", "git push --force-with-lease", "git push --force-with-lease=x:abc origin x",
    "git push --force-with-lease --force-if-includes origin x", "git push --no-force origin x", "git push --follow-tags",
    "git push -o ci.f origin x", "git push -o -f origin x", "git push origin a:b", "git push origin feat/a+b",
    "git push origin fix-f", "git fetch -f", "git fetch origin +a:b", "git tag -f v1", "git checkout -f x",
    "git commit -m 'refuse git push --force'", "echo git push -f", "grep -rn 'git push --force' docs",
    "git push origin x; date +%F", "git push && ls -f", "make x; git push --force-with-lease", "make x; git commit -m 'push rejects force, +prefix and -f'",
    "python3 -c \"import subprocess; subprocess.run(['git', 'push', '--force-with-lease'])\"",
])
def test_other_pushes_are_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- Stashes ----

@pytest.mark.parametrize("command", [
    "git stash clear", "git -C /srv/r stash clear", "git-stash clear", "git stash list && git stash clear",
    "bash -c 'git stash clear'", "echo $(git stash clear)", "nohup git stash clear", "echo clear | xargs git stash",
    "git submodule foreach git stash clear", "bash <<'EOF'\ngit stash clear\nEOF", "make x; git stash clear",
    "python3 -c \"import subprocess; subprocess.run(['git', 'stash', 'clear'])\"",
])
def test_a_stash_clear_is_refused(command: str) -> None:
    assert _rule(command) == "git-stash-clear"


@pytest.mark.parametrize("command", [
    "git stash", "git stash drop", "git stash drop 'stash@{0}'", "git stash pop", "git stash push -m clear",
    "git stash list | cut -d: -f1 | xargs -n1 git stash drop", "git stash; clear", "git commit -m 'refuse git stash clear'",
    "make x; git stash push -m 'clear the build'",
])
def test_other_stash_commands_are_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- Worktrees ----

@pytest.mark.parametrize("command", [
    "git worktree remove --force .worktrees/x", "git worktree remove .worktrees/x --force", "git worktree remove -f x",
    "git worktree remove -ff x", "git worktree remove --fo x", "git worktree remove --force /home/alice/w",
    "git -C /srv/r worktree remove --force /srv/w", "git worktree remove --force \"$W\"", "git worktree remove --force",
    "git-worktree remove -f x", "bash -c 'git worktree remove -f x'", "cd r && git worktree remove --force x",
    "git worktree list | xargs -n1 git worktree remove --force", "ls | xargs -I% git worktree remove --force /tmp/%",
    "find /home/alice/w -maxdepth 1 -exec git worktree remove --force {} \\;", "bash <<'EOF'\ngit worktree remove -f x\nEOF",
    "python3 -c \"import subprocess; subprocess.run(['git', 'worktree', 'remove', '--force', 'x'])\"",
    # git reads a relative name as the end of any worktree's path, so the working directory does not decide.
    "cd /tmp && git worktree remove --force x",
    "git worktree remove --force /tmp", "git worktree remove --force /tmp/../home/alice/w",
    "ln -s /home/alice/w /tmp/w; git worktree remove --force /tmp/w",
    "git worktree move /home/alice/w /tmp/w; git worktree remove --force /tmp/w",
    "sqlite3 a.db '.shell git worktree remove --force /tmp/x'", "make x; git worktree remove --force /tmp/x",
])
def test_a_forced_worktree_removal_is_refused(command: str) -> None:
    assert _rule(command) == "git-worktree-force-remove"


def test_a_relative_name_is_refused_from_a_temporary_working_directory() -> None:
    ctx = HookContext(cwd="/tmp", shared_tmp=bash_hard_deny.shared_tmp_root())
    assert _rule("git worktree remove --force x", ctx) == "git-worktree-force-remove"


@pytest.mark.parametrize("command", [
    "git worktree remove --force /tmp/x", "git worktree remove -f '/tmp/x'", "git -C /srv/r worktree remove /tmp/x --force",
    "cd /srv/r && git worktree remove --force /tmp/x && git worktree prune", "bash -c 'git worktree remove -f /tmp/x'",
    "git worktree add /tmp/x main && ls /tmp/x; git worktree remove --force /tmp/x; git branch -d x",
    "git worktree remove .worktrees/x", "git worktree remove \"$W\"", "git worktree add -f x main", "git worktree list",
    "git worktree prune", "ls | xargs -n1 git worktree remove", "git worktree unlock x",
    "git commit -m 'refuse git worktree remove --force x'",
])
def test_other_worktree_commands_are_allowed(command: str) -> None:
    assert _rule(command) is None


def test_a_worktree_in_the_scratchpad_may_be_removed(tmp_path: Path) -> None:
    scratchpad = tmp_path.resolve() / "scratchpad"
    (scratchpad / "w").mkdir(parents=True)
    ctx = HookContext(cwd="/home/alice/project-alpha", scratchpad=scratchpad)
    assert _rule(f"git worktree remove --force {scratchpad}/w", ctx) is None
    assert _rule(f"git worktree remove --force {scratchpad}", ctx) == "git-worktree-force-remove"
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    (scratchpad / "link").symlink_to(outside)
    assert _rule(f"git worktree remove --force {scratchpad}/link", ctx) == "git-worktree-force-remove"


def test_a_worktree_removal_does_not_widen_other_deletes() -> None:
    assert _rule("git worktree remove --force /tmp/x; rm -rf /tmp/y") == "delete-outside-allowed"


# ---- Commands the hook cannot read ----

@pytest.mark.parametrize("command, rule", [
    ("bash <<EOF\ngit -C /srv/r push origin +x\nEOF", FORCE_PUSH), ("bash <<EOF\ngit push -uf origin x\nEOF", FORCE_PUSH),
    ("ssh host 'git -c a.b=c push --force'", FORCE_PUSH), ("\"$GIT\" push --force", FORCE_PUSH),
    ("ssh host \"$X git stash clear\"", STASH_CLEAR), ("bash <<EOF\ngit -C r stash clear\nEOF", STASH_CLEAR),
    ("ssh host \"$X git worktree remove x --force\"", forced_worktree_remove(lambda _word: True)),
])
def test_a_mention_in_a_command_it_cannot_read_counts(command: str, rule: GitDeletion) -> None:
    assert _detect_git_deletion(command, rule)


# ---- Messages and what stays allowed ----

@pytest.mark.parametrize("command, advice", [
    ("gh secret delete X", "ask them to run it"), ("gh variable delete X", "ask them to run it"),
    ("gh issue delete 1", "gh issue close"), ("git push -f", "--force-with-lease"),
    ("gh api graphql -f query='mutation{deleteRef(input:{}){x}}'", "ask them to run it"),
    ("git worktree remove -f x", "without --force"), ("git stash clear", "git stash drop"),
    ("git worktree remove --force /tmp/x && git pull", "in a command of its own"),
])
def test_each_refusal_says_what_to_do_instead(command: str, advice: str) -> None:
    denial = check_command_detailed(command, _CTX)
    assert denial is not None
    assert advice in denial.message


@pytest.mark.parametrize("command", [
    "git reset --hard", "git reset --hard origin/main", "git checkout -- .", "git restore .", "git stash drop",
    "gh cache delete --all", "gh run delete 1", "gh pr merge 1 --merge --delete-branch", "gh api -X PATCH repos/a/b -f x=y",
])
def test_what_the_user_left_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- Time ----

_CASES = {
    "pushes": "".join(f"git push origin a{i}; " for i in range(6_000)),
    "push-options": "git push " + "-q " * 60_000 + "; ",
    "worktrees": "".join(f"git worktree remove --force /tmp/w{i}; " for i in range(3_000)),
    "mentions": "make x; echo '" + "git worktree remove stash " * 6_000 + "'; ",
    "option-mentions": "make x; echo '" + "git -a b -c d " * 9_000 + "'; ",
    "graphql": "gh api graphql -f query='mutation {" + "a: b(c: \"deleteX(\") " * 7_000 + "}'; ",
    "graphql-quotes": "gh api graphql -f query='mutation {" + "\"\"\" : " * 20_000 + "}'; ",
    "graphql-escaped-blocks": "gh api graphql -f query='mutation {" + "\\\"\"\" " * 20_000 + "}'; ",
    "graphql-source": "gh api graphql -f query=\"$(cat <<'EOF'\nmutation {" + ": \"\"\" [\" " * 15_000 + "}\nEOF\n)\"; ",
    "graphql-source-escapes": "gh api graphql -f query=\"$(cat <<'EOF'\nmutation {" + ":\\\"\\\"\\\\\" " * 12_000 + "}\nEOF\n)\"; ",
    "graphql-calls": "".join(f"gh api graphql -f query=\"mutation$X {i}\"; " for i in range(4_000)),
}


@pytest.mark.parametrize("command", _CASES.values(), ids=_CASES.keys())
def test_the_hook_process_ends_in_time(command: str, tmp_path: Path) -> None:
    """The whole process: a hook past its 5 s limit lets the command run."""
    payload = {"tool_name": "Bash", "tool_input": {"command": command + "git stash clear"}, "cwd": str(tmp_path)}
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "hooks", "run", "bash-hard-deny"],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    assert time.monotonic() - start < 4.0
    assert done.returncode == 2
    assert "bash-hard-deny rule: " in done.stderr
