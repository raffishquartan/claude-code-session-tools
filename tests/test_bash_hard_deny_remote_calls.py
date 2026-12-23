"""bash-hard-deny: gh, curl, wget and git ref removal read from parsed words (change
read-remote-calls-from-words). Every string is only analysed, never run."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import AnalysisBudgetExceeded, HookContext, check_command_detailed

_CTX = HookContext(cwd="/home/alice/project-alpha", shared_tmp=bash_hard_deny.shared_tmp_root())
_URL = "https://api.example.com/x"


def _rule(command: str) -> str | None:
    denial = check_command_detailed(command, _CTX)
    return None if denial is None else denial.rule


# ---- gh ----

@pytest.mark.parametrize("command", [
    "gh api -X \"DELETE\" repos/a/b", "gh api --method 'DELETE' repos/a/b", "gh api -X=DELETE repos/a/b",
    "gh api --method=\"DELETE\" repos/a/b", "gh api -iX delete repos/a/b", "gh api repos/a/b -iXDELETE",
    "gh api repos/a/b --method \\\n  DELETE", "M=DELETE; gh api -X $M repos/a/b", "gh 'api' -X DELETE repos/a/b",
    "timeout 5 gh api -X 'DELETE' repos/a/b", "bash -c 'gh api -X \"DELETE\" repos/a/b'",
    "cat ids | xargs -I{} gh api -X 'DELETE' repos/a/b/{}", "echo $(gh api -X 'DELETE' x)",
    "OPTS='-i -X DELETE'; gh api $OPTS repos/a/b", "sqlite3 a.db \".shell gh api -iXDELETE x\"",
])
def test_every_spelling_of_a_gh_api_delete_is_refused(command: str) -> None:
    assert _rule(command) == "gh-api-delete"


@pytest.mark.parametrize("command", [
    "gh -R a/b release delete v1", "gh release -R a/b delete v1", "gh release --repo a/b delete v1 --yes",
    "gh --repo=a/b release delete v1", "gh release 'delete' v1", "gh release delete", "gh release \"rm\" v1",
    "gh release delete-asset v1 x.zip", "gh release delete-asset v1 x.zip --yes",
    "gh -R a/b release delete-asset v1 x.zip", "cat tags | xargs -n1 gh -R a/b release delete",
])
def test_every_spelling_of_a_release_delete_is_refused(command: str) -> None:
    assert _rule(command) == "gh-release-delete"


@pytest.mark.parametrize("command", [
    "gh repo delete", "gh repo delete a/b --yes", "gh repo delete --yes a/b", "gh repo 'delete' a/b",
    "/opt/homebrew/bin/gh repo delete a/b", "cd x && gh repo delete a/b --yes", "cat repos | xargs gh repo delete --yes",
    "sh -c 'gh repo delete a/b --yes'", "gh repo delete a/b --yes --help=false",
    "gh repo delete a/b --help=0", "gh repo delete a/b --help=False",
])
def test_a_repository_delete_is_refused(command: str) -> None:
    assert _rule(command) == "gh-repo-delete"


@pytest.mark.parametrize("command", [
    "gh api repos/a/b", "gh api -X GET repos/a/b", "gh api --method 'GET' x", "gh api -X POST repos/a/b/issues -f title=x",
    "gh api repos/a/b --jq '.delete'", "gh repo view a/b", "gh repo list", "gh repo clone a/delete",
    "gh repo delete --help", "gh repo delete a/b -h", "gh release delete-asset --help", "gh help repo delete",
    "gh release view v1", "gh release create delete", "gh release download v1 -p delete", "gh pr create --title 'gh repo delete'",
    "gh issue create -b 'gh repo delete a/b'", "echo gh repo delete a/b", "grep -rn 'gh repo delete' docs",
    "git commit -m 'refuse gh repo delete'", "cat > notes.md <<'EOF'\ngh repo delete a/b\nEOF",
    # The user has not decided about these.
    "gh issue delete 1", "gh label delete x", "gh cache delete 1", "gh run delete 1", "gh secret delete X",
    "gh pr merge 1 --squash --delete-branch",
])
def test_other_gh_commands_are_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- curl and wget ----

@pytest.mark.parametrize("command", [
    f"curl -X 'DELETE' {_URL}", f"curl -sXDELETE {_URL}", f"curl -sX 'POST' {_URL}", f"curl --request=DELETE {_URL}",
    f"curl --request \"PUT\" {_URL}", f"curl {_URL} --req 'patch'", f"M=DELETE; curl -X \"$M\" {_URL}",
    f"wget --method=DELETE {_URL}", f"wget --method 'put' {_URL}", f"wget --meth=POST --body-data=x {_URL}",
    f"wget2 --method=PATCH {_URL}", f"bash -c \"curl -X 'DELETE' {_URL}\"", f"nohup curl -X 'DELETE' {_URL} &",
    f"cat ids | xargs -I{{}} curl -X 'DELETE' {_URL}/{{}}", f"find . -name '*.id' -exec curl -X 'DELETE' {_URL} \\;",
    f"curl {_URL} --next -X 'DELETE' {_URL}", f"psql -c '\\! curl -s -X \"DELETE\" {_URL}'",
    f"http DELETE {_URL}", f"http --json post {_URL} a=b", f"http -a u:p DELETE {_URL}", f"xh put {_URL}", f"https PATCH {_URL}",
])
def test_every_spelling_of_a_changing_method_is_refused(command: str) -> None:
    assert _rule(command) == "curl-mutation"


@pytest.mark.parametrize("command", [
    f"curl --json '{{}}' {_URL}", f"curl -F a=@f {_URL}", f"curl -sF a=b {_URL}", f"curl --form a=b {_URL}",
    f"curl --form-string a=b {_URL}", f"curl -T f {_URL}", f"curl -sT- {_URL}", f"curl --upload-file f {_URL}",
    f"curl --data=x {_URL}", f"curl -da=b {_URL}", f"curl -sd a=b {_URL}", f"curl -sSLda=b {_URL}", f"curl {_URL} -d'a'",
    f"curl --data-ascii x {_URL}", f"curl --data-raw=x {_URL}", f"curl --data-urlencode=q=x {_URL}", f"curl --dat x {_URL}",
    f"wget --post-data=x {_URL}", f"wget --post-data x {_URL}", f"wget --post-file=f {_URL}", f"wget -q --post-f f {_URL}",
    f"curl -G -da=b {_URL} --next -da=b {_URL}", f"curl -G -F a=b {_URL}", f"ssh h \"curl --json '{{}}' {_URL}\"",
])
def test_every_way_of_sending_data_is_refused(command: str) -> None:
    assert _rule(command) == "curl-data"


@pytest.mark.parametrize("command", [
    f"curl {_URL}", f"curl -sSfLo out {_URL}", f"curl -fsSL -o d {_URL}", f"curl -X GET {_URL}", f"curl -X 'HEAD' {_URL}",
    f"curl -I {_URL}", f"curl -so /dev/null {_URL}", f"curl -sD- {_URL}", f"curl -H 'X-Mode: DELETE' {_URL}",
    f"curl -Gda=b {_URL}", f"curl -G --data-urlencode=q=x {_URL}", f"curl --get -da=b {_URL}",
    f"curl --request-target /delete {_URL}", f"curl --form-escape {_URL}", f"curl -w '%{{http_code}}' {_URL}",
    f"curl -u a:b {_URL}/delete", f"curl -sX \"$METHOD\" {_URL}", "curl --help data", f"curl -C - -O {_URL}/d.tgz",
    f"wget {_URL}", f"wget -qO- {_URL}", f"wget --method=GET {_URL}", f"wget -nd -P d {_URL}", f"http {_URL}", f"http GET {_URL}",
    f"xh {_URL}/delete", "grep -rn 'curl --json' docs", "echo curl --json x", "git commit -m 'refuse curl -F'",
    "brew install http post",
])
def test_reads_with_curl_and_wget_are_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- Git refs ----

@pytest.mark.parametrize("command", [
    "git update-ref -d refs/heads/x", "git -C /srv/r update-ref -d refs/heads/x abc", "git update-ref --no-deref -d HEAD",
    "git update-ref -zd refs/heads/x", "git update-ref -m gone -d refs/heads/x", "git update-ref 'refs/heads/x' " + "0" * 40,
    "git update-ref --stdin < f", "printf 'delete refs/heads/x\\n' | git update-ref --stdin", "git update-ref --std -z",
    "git-update-ref -d refs/heads/x", "git for-each-ref --format='%(refname)' | xargs -n1 git update-ref -d",
    "echo '-d refs/heads/x' | xargs git update-ref", "sh -c 'git update-ref -d refs/heads/x'",
    "git submodule foreach 'git update-ref -d refs/heads/x'", "git submodule foreach git update-ref -d refs/heads/x",
    "ssh h \"$(cat f) git update-ref -d refs/heads/x\"",
    "echo '-D x' | xargs git branch", "cat names | xargs git branch x", "cat names | xargs -n2 git -C /srv/r branch",
    "python3 -c \"import subprocess; subprocess.run(['git', 'branch', '-D', 'x'])\"",
    "python3 -c \"import os; os.system('git update-ref -d refs/heads/x')\"",
    "python3 -c \"import subprocess as s; s.run(['git', 'branch', '-D', name])\"",
    "python3 -c \"import subprocess as s; s.run('cd r; git branch -df x', shell=True)\"",
])
def test_removing_a_local_ref_is_refused(command: str) -> None:
    denial = check_command_detailed(command, _CTX)
    assert denial is not None
    assert denial.rule in ("git-branch-force-delete", "unreadable-code")
    assert denial.rule == "git-branch-force-delete" or command.startswith("ssh")


@pytest.mark.parametrize("command", [
    "git send-pack origin :refs/heads/x", "git send-pack origin +:refs/heads/x", "git send-pack --mirror origin",
    "git send-pack --stdin origin < refs", "git-send-pack origin :refs/heads/x", "cat refs | xargs git send-pack origin",
    "bash -c 'git send-pack origin :refs/heads/x'",
    "python3 -c \"import subprocess; subprocess.run(['git', 'push', 'origin', '--delete', 'x'])\"",
])
def test_removing_a_remote_ref_is_refused_without_a_query(command: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def query(_delete: object, _cwd: object) -> None:
        raise AssertionError("asked GitHub")
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", query)
    assert _rule(command) == "git-push-delete"


@pytest.mark.parametrize("command", [
    "git branch --merged | xargs git branch -d", "git branch --merged main | grep -v main | xargs -n 1 git branch -d",
    "git branch --merged | xargs -r git -C /srv/r branch --delete", "git branch -d x", "cat names | xargs git branch --list",
    "git update-ref refs/heads/x abc123", "git update-ref -m 'add d' refs/heads/x abc123", "git update-ref --create-reflog refs/x abc",
    "git update-ref -m -d refs/heads/x abc123", "git send-pack origin refs/heads/x", "git send-pack origin a:refs/heads/a",
    "git send-pack --dry-run --all origin", "git log --grep 'update-ref -d'", "echo git update-ref -d x",
    "git commit -m 'refuse git update-ref -d'",
    "python3 -c \"import subprocess; subprocess.run(['git', 'branch', '-d', 'x'])\"",
    "python3 -c \"import subprocess; subprocess.run(['git', 'commit', '-m', 'refuse git branch -D'])\"",
    "python3 -c \"print('git branch -D x')\"",
])
def test_other_git_commands_are_allowed(command: str) -> None:
    assert _rule(command) is None


_IN_PYTHON = "python3 -c \"import subprocess as s; s.run({})\""


@pytest.mark.parametrize("arguments", [
    "['git','commit','-m','stop; git branch -D x is refused']", "['git','commit','-m','note: (git branch -D x)']",
    "['git','commit','-m','don\\'t git branch -D']", "['git','log','--grep','a | git push origin --delete b']",
])
def test_an_argument_of_a_python_git_command_is_not_read_as_shell(arguments: str) -> None:
    assert _rule(_IN_PYTHON.format(arguments)) is None


@pytest.mark.parametrize("arguments", [
    "['bash','-c','cd r && git branch -D x']", "['git branch -D x'], shell=True", "('git','-C','a b','branch','-D','x')",
    "['git branch -D $0','x'], shell=True",
])
def test_a_deletion_in_a_python_list_is_still_refused(arguments: str) -> None:
    assert _rule(_IN_PYTHON.format(arguments)) == "git-branch-force-delete"


# ---- Time ----

@pytest.mark.parametrize("uses", ["$A" * 1_000, "$A " * 1_000], ids=["one-word", "many-words"])
@pytest.mark.parametrize("program", ["curl", "gh"])
def test_a_variable_written_out_too_often_is_refused(program: str, uses: str) -> None:
    """Splitting gigabytes of text is one call, which the hook's timer cannot interrupt."""
    with pytest.raises(AnalysisBudgetExceeded):  # main() refuses this as analysis-error
        _rule(f"A='{'ab ' * 1_000}'; {program} {uses}")



_CASES = {
    "curl-options": "curl " + "-s " * 60_000 + "u; ",
    "curl-cluster": "curl -" + "s" * 150_000 + " u; ",
    "curl-commands": "".join(f"curl -so f{i} u; " for i in range(9_000)),
    "curl-groups": "curl " + "-G -da --next " * 12_000 + "; ",
    "curl-variables": "A=-s; curl " + "$A " * 40_000 + "; ",
    "gh-options": "gh " + "-R a " * 40_000 + "; ",
    "gh-commands": "".join(f"gh api -q {i} x; " for i in range(9_000)),
    "wget-options": "wget " + "--post " * 1 + "-q " * 60_000 + "; ",
    "update-refs": "".join(f"git update-ref r{i} abc; " for i in range(6_000)),
    "xargs-branches": "".join(f"ls | xargs git branch -d b{i}; " for i in range(4_000)),
    "python-git": "python3 -c \"import os\n" + "os.system('git status')\n" * 7_000 + "\"; ",
    "many-python-git": "".join(f"python3 -c \"import os; os.system('git log {i}')\"; " for i in range(1_500)),
    "mentions": "ssh h '" + "git update-ref " * 11_000 + "'; ",
}


@pytest.mark.parametrize("command", _CASES.values(), ids=_CASES.keys())
def test_the_hook_process_ends_in_time(command: str, tmp_path: Path) -> None:
    """The whole process: a hook past its 5 s limit lets the command run."""
    payload = {
        "tool_name": "Bash", "tool_input": {"command": command + "git update-ref -d x"}, "cwd": str(tmp_path),
    }
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "hooks", "run", "bash-hard-deny"],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    assert time.monotonic() - start < 4.0
    assert done.returncode == 2
    assert "bash-hard-deny rule: " in done.stderr
