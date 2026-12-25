"""Which shell commands the confirmation gate treats as needing a code."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from hooks.shell_actions import detect_command

PROTECTED = frozenset({"main", "master"})


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=alice", "-c", "user.email=alice@example.com", *args],
        cwd=cwd, check=True, capture_output=True,
    )


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone with main and feat/x, both pushed, and a tag; checked out on feat/x."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    work = tmp_path / "work"
    _git(tmp_path, "clone", str(remote), str(work))
    _git(work, "checkout", "-b", "main")
    _git(work, "commit", "--allow-empty", "-m", "one")
    _git(work, "push", "-u", "origin", "main")
    _git(work, "checkout", "-b", "feat/x")
    _git(work, "push", "-u", "origin", "feat/x")
    _git(work, "tag", "rel")
    return work


def _kinds(command: str, cwd: Path | None) -> set[str]:
    return {a.kind for a in detect_command(command, str(cwd) if cwd else None, PROTECTED)}


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push origin master",
        "git push origin HEAD:main",
        "git push origin +feat/x:refs/heads/main",
        "git push upstream feat/x main",
        "git push --all origin",
        "git push --mirror",
        "git push --tags",
        "git push --follow-tags origin feat/x",
        "git push origin v1.2.0",
        "git push origin refs/tags/anything",
        "git push origin tag anything",
        "git push origin rel",
        "git push origin :",
        "git push origin 'refs/heads/*:refs/heads/*'",
        'git push origin "$BRANCH"',
        "git send-pack origin feat/x",
        "git -c alias.p=push p origin main",
        "env FOO=1 git push origin main",
        "timeout 60 git push origin main",
        "bash -c 'git push origin main'",
        "echo ok && git push origin main",
        "eval git push origin main",
        "echo main | xargs git push origin",
        "gh pr merge 12 --squash",
        "gh release create v1.0.0 --notes x",
        "gh release upload v1.0.0 dist/x.whl",
        "gh api -X PUT repos/o/r/pulls/3/merge",
        "gh api repos/o/r/git/refs -f ref=refs/heads/main -f sha=abc",
        "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
        "gh workflow run release.yml",
        "uv publish",
        "twine upload dist/*",
        "npm publish",
    ],
)
def test_publish_commands(command: str, repo: Path) -> None:
    assert "publish" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push origin feat/x",
        "git push -u origin HEAD",
        "git push --force-with-lease origin feat/x",
        "git push --dry-run origin main",
        "git push -n origin main",
        "git commit -m 'explain git push origin main'",
        "grep -rn 'git push origin main' .",
        "git log --oneline main",
        "git fetch origin main",
        "git pull origin main",
        "gh pr create --base main --title x --body y",
        "gh pr view 12",
        "gh release view v1.0.0",
        "gh api repos/o/r/pulls/3",
        "echo 'gh pr merge 12'",
        "uv run pytest -q",
    ],
)
def test_ordinary_commands_are_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


@pytest.mark.parametrize("command", ["git push", "git push origin", "git push origin HEAD", "git push -u origin @"])
def test_bare_push_from_a_protected_branch(command: str, repo: Path) -> None:
    _git(repo, "checkout", "main")
    assert "publish" in _kinds(command, repo)


def test_bare_push_from_a_branch_tracking_main(repo: Path) -> None:
    _git(repo, "checkout", "-b", "topic", "--track", "origin/main")
    _git(repo, "config", "push.default", "upstream")
    assert "publish" in _kinds("git push", repo)


@pytest.mark.parametrize(
    "setting",
    [("push.default", "matching"), ("remote.origin.push", "refs/heads/*:refs/heads/*"), ("push.followTags", "true")],
)
def test_bare_push_with_settings_that_widen_it(setting: tuple[str, str], repo: Path) -> None:
    _git(repo, "config", *setting)
    assert "publish" in _kinds("git push", repo)


def test_bare_push_after_cd_and_dash_c(repo: Path, tmp_path: Path) -> None:
    _git(repo, "checkout", "main")
    assert "publish" in _kinds(f"cd {repo} && git push", tmp_path)
    assert "publish" in _kinds(f"git -C {repo} push", tmp_path)
    _git(repo, "checkout", "feat/x")
    assert _kinds(f"cd {repo} && git push", tmp_path) == set()


@pytest.mark.parametrize("command", ["git push", "cd \"$D\" && git push", "git -C \"$D\" push"])
def test_bare_push_in_an_unknown_folder(command: str, tmp_path: Path) -> None:
    assert "publish" in _kinds(command, tmp_path)


def test_alias_that_pushes(repo: Path) -> None:
    _git(repo, "config", "alias.ship", "push origin main")
    assert "publish" in _kinds("git ship", repo)


def test_script_file_that_pushes(repo: Path) -> None:
    (repo / "ship.sh").write_text("#!/bin/sh\ngit push origin main\n")
    assert "publish" in _kinds("bash ship.sh", repo)
    assert "publish" in _kinds("./ship.sh", repo)


def test_summary_says_what_happens(repo: Path) -> None:
    [action] = detect_command("git push origin HEAD:main", str(repo), PROTECTED)
    assert "main" in action.summary and "origin" in action.summary


@pytest.mark.parametrize(
    "command",
    [
        "aws s3 rm s3://bucket/key",
        "aws --profile p --region eu-west-2 s3 rb s3://bucket --force",
        "aws s3 sync ./d s3://bucket --delete",
        "aws s3 mv s3://bucket/a ./a",
        "aws s3api delete-object --bucket b --key k",
        "aws dynamodb delete-table --table-name t",
        "aws rds delete-db-instance --db-instance-identifier d",
        "aws cognito-idp admin-delete-user --user-pool-id p --username u",
        "aws ec2 terminate-instances --instance-ids i",
        "aws kms schedule-key-deletion --key-id k",
        "aws logs delete-log-group --log-group-name g",
        "aws dynamodb batch-write-item --request-items file://x.json",
        "gcloud sql instances delete mydb",
        "gcloud storage rm -r gs://bucket",
        "gsutil -m rm -r gs://bucket",
        "bq rm -f dataset.table",
        "az storage account delete -n s",
        "cdk destroy",
        "npx cdk destroy --all",
        "uv run aws s3 rm s3://bucket/key",
    ],
)
def test_cloud_delete_commands(command: str, repo: Path) -> None:
    assert "cloud-delete" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "aws s3 ls s3://bucket",
        "aws s3 cp ./a s3://bucket/a",
        "aws s3 sync ./d s3://bucket",
        "aws s3 rm s3://bucket/key --dryrun",
        "aws dynamodb describe-table --table-name delete-table",
        "gcloud sql instances list",
        "az group show -n g",
        "cdk diff",
    ],
)
def test_cloud_reads_are_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


@pytest.mark.parametrize(
    "command",
    [
        "gh repo edit o/r --visibility public --accept-visibility-change-consequences",
        "gh repo create r --public",
        "gh api -X PUT repos/o/r/collaborators/bob",
        "gh api -X DELETE repos/o/r/branches/main/protection",
        "gh api repos/o/r/rulesets --input rules.json",
        "gh gist create notes.md --public",
        "aws s3api put-bucket-acl --bucket b --acl public-read",
        "aws s3api put-public-access-block --bucket b --public-access-block-configuration x",
        "aws s3 presign s3://bucket/key",
        "aws s3 cp a s3://bucket/a --acl public-read",
        "aws lambda add-permission --function-name f",
        "aws ram create-resource-share --name n",
        "aws iam create-user --user-name u",
        "gcloud projects add-iam-policy-binding p --member m --role r",
        "az role assignment create --assignee a --role r",
    ],
)
def test_sharing_commands(command: str, repo: Path) -> None:
    assert "sharing" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "gh repo create r --private",
        "gh repo edit o/r --description x",
        "gh api repos/o/r/collaborators",
        "aws s3api get-bucket-policy --bucket b",
        "gcloud projects get-iam-policy p",
    ],
)
def test_sharing_reads_are_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


@pytest.mark.parametrize(
    "command",
    [
        "echo '{}' > ~/.claude/settings.json",
        "jq . x.json >> ~/.claude/settings.local.json",
        "cp x.json ~/.claude/settings.json",
        "mv ~/.claude/settings.json /tmp/s",
        "sed -i '' s/a/b/ .claude/settings.json",
        "cd ~/.claude && sed -i s/a/b/ settings.json",
        "tee ~/.claude/hooks/x.sh < a",
        "ln -sf /dev/null ~/.local/share/claude/gate.db",
        "truncate -s 0 ~/.config/ccst/gate-required.json",
        "mv ~/.claude ~/.claude.bak",
        "python3 -c \"open('/home/alice/.claude/settings.json','w').write('{}')\"",
        "ccst hooks uninstall --apply",
        "uv tool uninstall claude-code-session-tools",
        "uv tool install --reinstall ./claude-code-session-tools",
        "git config --global core.hooksPath /tmp/none",
        "git -c core.hooksPath=/dev/null push origin feat/x",
        "git push --no-verify origin feat/x",
    ],
)
def test_gate_config_commands(command: str, repo: Path) -> None:
    assert "gate-config" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/.claude/settings.json",
        "jq .env ~/.claude/settings.json",
        "grep -n hooks ~/.claude/settings.json > out.txt",
        "cp ~/.claude/settings.json ./backup.json",
        "python3 -c \"import json;print(json.load(open('/home/alice/.claude/settings.json')))\"",
        "ccst hooks list",
        "ccst gate verify",
        "uv tool list",
        "echo x > notes/settings.json",
    ],
)
def test_reading_gate_config_is_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


def test_unreadable_command_that_mentions_a_push(repo: Path) -> None:
    assert "publish" in _kinds("$G push origin main", repo)
    assert "publish" in _kinds("git push origin main 'unterminated", repo)


# ---------- found by review of the proposal ----------


@pytest.mark.parametrize(
    "command",
    [
        "git checkout main && git merge feat/x && git push",
        "git switch main && git push origin HEAD",
        "git switch - && git push",
        "gh pr checkout 4 && git push",
        "git tag release-1 && git push origin release-1",
        "gh repo create o/r --private --source=. --push",
        "docker push registry.example.com/app:latest",
        "make release",
        "npm run publish",
        "ccsched add --id x --cadence every:1d --command git push origin main",
        "ccsched add --id x --cadence every:1d --command 'git push origin main'",
    ],
)
def test_publish_found_by_review(command: str, repo: Path) -> None:
    assert "publish" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b feat/y && git push -u origin HEAD",
        "git switch feat/x && git push",
        "git checkout -- README.md && git push",
        'git push -u origin "$(git branch --show-current)"',
        'git push origin "$(git rev-parse --abbrev-ref HEAD)"',
        "git tag local-only && git push origin feat/x",
        "make test",
        "docker pull app",
    ],
)
def test_free_found_by_review(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


def test_switching_away_from_main_first_is_free(repo: Path) -> None:
    _git(repo, "checkout", "main")
    assert _kinds("git checkout feat/x && git push", repo) == set()


def test_computed_current_branch_that_is_main(repo: Path) -> None:
    _git(repo, "checkout", "main")
    assert "publish" in _kinds('git push origin "$(git branch --show-current)"', repo)


@pytest.mark.parametrize(
    "command",
    ["cp /tmp/settings.json ~/.claude/", "mv /tmp/pre-push ~/.config/git/hooks/", "tee ~/.config/git/hooks/pre-push"],
)
def test_more_gate_config(command: str, repo: Path) -> None:
    assert "gate-config" in _kinds(command, repo)


# ---------- found by code review ----------


@pytest.mark.parametrize(
    "command",
    [
        "python3 -c \"import json,os; json.dump({}, open(os.path.expanduser('~/.claude/settings.json'),'w'))\"",
        "python3 - <<'PY'\nfrom pathlib import Path\np=Path.home()/'.claude'/'settings.json'\np.write_text('{}')\nPY",
        "python3 - <<'PY'\nimport os\np=os.path.join(os.environ['HOME'],'.claude','settings.json')\nopen(p,'w').write('{}')\nPY",
        "python3 - <<'PY'\nfrom pathlib import Path\nPath('/home/alice/.claude/settings.json').open('w')\nPY",
        'S=~/.claude/settings.json; jq . "$S" > /tmp/x && cp /tmp/x "$S"',
        "f=$HOME/.claude/settings.json; echo '{}' > \"$f\"",
        "jq '.a=1' ~/.claude/settings.json | sponge ~/.claude/settings.json",
        "yq -i '.a=1' ~/.claude/settings.json",
        "curl -o ~/.claude/settings.json https://example.com/s",
        "sed -Ei s/a/b/ ~/.claude/settings.json",
        "rsync -a config/ ~/.claude/",
        "cp -R config/. ~/.claude/",
        'sqlite3 ~/.local/share/claude/gate.db "DELETE FROM uses"',
        "git config --global --unset-all core.hooksPath",
        "git config --global unset core.hooksPath",
        "pip uninstall -y claude-code-session-tools",
    ],
)
def test_gate_config_found_by_code_review(command: str, repo: Path) -> None:
    assert "gate-config" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "sqlite3 -readonly ~/.local/share/claude/gate.db 'select 1'",
        "mv notes.md .claude/",
        "python3 -c \"print(open('/home/alice/.claude/settings.json').read())\"",
        "cp -R ~/.claude/skills ./backup",
    ],
)
def test_gate_config_reads_stay_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


def test_installing_from_a_checkout_of_the_package(repo: Path) -> None:
    (repo / "pyproject.toml").write_text('[project]\nname = "claude-code-session-tools"\n')
    assert "gate-config" in _kinds("uv tool install --reinstall .", repo)


@pytest.mark.parametrize(
    "command",
    [
        "git push origin HEAD:heads/main",
        "git push origin HEAD:tags/x",
        "git -c push.default=matching push",
        "git tag -am note release-2026 && git push origin release-2026",
        "gh repo sync o/r --branch main",
        "gh api repos/o/r/merges -fbase=main -fhead=feature",
        "gh api --hostname github.com repos/o/r/merges -f base=main",
        'Q=\'mutation { mergePullRequest(input: {}) { x } }\'; gh api graphql -f query="$Q"',
        'gh api graphql -f query="$(cat m.graphql)"',
        "gh api graphql --input=m.json",
        'gh api "$URL" -X PUT',
        "python3 -m twine upload dist/*",
        "python -m uv publish",
        "uv --project x publish",
        "npm --workspace a publish",
        "cargo +nightly publish",
        "yarn npm publish",
        "yarn release",
        "pnpm release",
        "npm run release:prod",
        "docker image push a",
        "docker buildx build --push -t a .",
        "docker compose push",
        "chezmoi git -- push origin main",
        "gh workflow run publish.yml",
    ],
)
def test_publish_found_by_code_review(command: str, repo: Path) -> None:
    assert "publish" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "cat > n.md <<'EOF'\nx\nEOF\npython3 b.py; git push origin feat/x",
        "gh workflow run test.yml",
        "git push -u origin $(git branch --show-current)",
        "git switch --create feat/y && git push -u origin HEAD",
        "uv publish --dry-run",
        "npm publish --dry-run",
        "gh pr merge --help",
        "gh pr merge 3 --disable-auto",
        "gh api -X PATCH repos/o/r -F private=true",
        "printf 'a\\0b' | xargs -0 git log",
    ],
)
def test_free_found_by_code_review(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set()


@pytest.mark.parametrize("separator", ["\n", " ; "])
def test_cd_ended_by_newline_or_semicolon(separator: str, repo: Path, tmp_path: Path) -> None:
    assert _kinds(f"cd {repo}{separator}git push", tmp_path) == set()
    _git(repo, "checkout", "main")
    assert "publish" in _kinds(f"cd {repo}{separator}git push", tmp_path)


def test_a_checkout_in_another_repository_does_not_count(repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    _git(tmp_path, "clone", str(tmp_path / "remote.git"), str(other))
    assert "publish" in _kinds(f"git -C {repo} checkout feat/x && git push", other)
    _git(repo, "checkout", "main")
    assert _kinds(f"git -C {other} switch -c feat/y && git -C {other} push -u origin HEAD", repo) == set()


@pytest.mark.parametrize(
    "command",
    [
        "aws iam attach-user-policy --user-name u --policy-arn a",
        "aws iam put-role-policy --role-name r --policy-name p --policy-document d",
        "aws iam add-user-to-group --user-name u --group-name g",
        "aws iam create-login-profile --user-name u",
        "aws ec2 authorize-security-group-ingress --group-id g --cidr 0.0.0.0/0",
        "aws kms put-key-policy --key-id k --policy p",
        "aws kms create-grant --key-id k",
        "aws s3 cp a s3://b/a --acl=public-read",
        "aws s3api put-object --bucket b --key k --grant-read uri=x",
        "gcloud run deploy s --allow-unauthenticated",
        "gsutil defacl ch -u AllUsers:R gs://b",
        "gsutil -m acl ch -u AllUsers:R gs://b",
        "gcloud projects set-iam-policy p policy.json",
        "gh repo create r --public=true",
        "gh gist create notes.md",
        "aws-vault exec p -- aws iam create-user --user-name u",
        "gh api graphql -f query='mutation { updateBranchProtectionRule(input: {}) { x } }'",
    ],
)
def test_sharing_found_by_code_review(command: str, repo: Path) -> None:
    assert "sharing" in _kinds(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "bq --project_id p rm -f d.t",
        "bq --location US rm -r ds",
        "cdk --app x destroy",
        "pulumi -C infra destroy --yes",
        "serverless --stage prod remove",
        "gcloud --project p storage rm -r gs://b",
        "az storage blob delete-batch -s c",
        "gsutil -m rsync -rd ./d gs://b",
        "aws-vault exec p -- aws s3 rm s3://b/k",
    ],
)
def test_cloud_delete_found_by_code_review(command: str, repo: Path) -> None:
    assert "cloud-delete" in _kinds(command, repo)


def test_protected_branches_can_be_chosen(repo: Path) -> None:
    def kinds(command: str) -> set[str]:
        return {a.kind for a in detect_command(command, str(repo), frozenset({"trunk"}))}

    assert "publish" in kinds("git push origin trunk")
    assert kinds("git push origin main") == set()


def test_script_that_calls_a_script(repo: Path) -> None:
    (repo / "inner.sh").write_text("#!/bin/sh\ngit push origin main\n")
    (repo / "outer.sh").write_text("#!/bin/sh\nbash inner.sh\n")
    assert "publish" in _kinds("bash outer.sh", repo)


def test_a_script_too_big_to_read_asks(repo: Path) -> None:
    (repo / "big.sh").write_text("#!/bin/sh\n" + "# x\n" * 40_000)
    assert "publish" in _kinds("bash big.sh", repo)


@pytest.mark.parametrize(
    "command",
    [
        "python3 -c \"import subprocess; subprocess.run(['git','push','origin','main'])\"",
        "git branch -m main && git push origin HEAD",
        "git push --repo=origin main",
    ],
)
def test_other_publish_paths(command: str, repo: Path) -> None:
    assert "publish" in _kinds(command, repo)


# ---------- terraform ----------

_DIGEST = "a" * 64
_APPLY = f"ccst tf apply p.tfplan --sha256 {_DIGEST} --creates 1 --updates 0 --destroys 'aws_instance.a[\"x\"]'"


def _refused(command: str, cwd: Path) -> bool:
    return any(a.refused for a in detect_command(command, str(cwd), frozenset({"main"})))


@pytest.mark.parametrize(
    "command",
    [
        "terraform apply", "terraform -chdir=infra apply -auto-approve p.tfplan", "tofu destroy",
        "terraform-1.9 apply", "/opt/bin/terraform apply", "terraform test", "terragrunt run --all apply",
        "terragrunt run -- apply", "terragrunt apply-all", "terraform $ACTION",
        "echo apply | xargs terraform", "docker run -v .:/w hashicorp/terraform:1.9 apply",
        "chamber exec svc -- terraform destroy", "bash -c 'terraform apply'",
        "aws-vault exec p -- terraform apply", "T=terraform; $T apply",
        "terraform apply && git push origin main",
        "ccst tf apply p --sha256 $(shasum -a 256 p) --creates 0 --updates 0",
        f"{_APPLY} && echo done", f"cp other p.tfplan; {_APPLY}", f"CCST_TF_PROTECTED_TYPES= {_APPLY}",
        f"uv run {_APPLY}", f"python3 -m cc_session_tools.cli.{_APPLY}",
        f"ccst tf apply p --sha256 {_DIGEST} --creates 0 --updates 0 --destroys $LIST",
        "terraform state rm $(terraform state list)",
    ],
)
def test_terraform_refused(command: str, repo: Path) -> None:
    assert _refused(command, repo), command


@pytest.mark.parametrize(
    "command",
    [
        _APPLY, "terraform state rm aws_instance.a", "terraform state mv a b", "terraform workspace delete x",
        "terraform force-unlock 1", "terraform import a.b i", "terraform init -migrate-state",
        "make apply", "make tf-destroy", "npm run tf:apply", "cdktf deploy", "pulumi up",
        "gh workflow run terraform-apply.yml", "gh pr comment 3 --body 'atlantis apply'",
    ],
)
def test_terraform_needs_a_code(command: str, repo: Path) -> None:
    assert "terraform" in _kinds(command, repo) and not _refused(command, repo), command


@pytest.mark.parametrize(
    "command",
    [
        "terraform plan -destroy -out=x.tfplan", "terraform init", "terraform validate",
        "terraform apply -help", "terraform state list", "terraform state rm -dry-run a.b",
        "terraform show -json p", "grep -r 'terraform apply' .", "echo terraform apply",
        "git commit -m 'run terraform apply later'", "ccst tf review p.tfplan", "ccst tf apply --help",
        "ls terraform/apply",
    ],
)
def test_terraform_free(command: str, repo: Path) -> None:
    assert _kinds(command, repo) == set(), command


def test_terraform_apply_in_a_script_is_refused(repo: Path) -> None:
    (repo / "up.sh").write_text("#!/bin/sh\nterraform apply -auto-approve\n")
    assert _refused("bash up.sh", repo)


@pytest.mark.parametrize(
    "command",
    [
        "docker run img sh -c 'terraform apply'", "kubectl exec p -- sh -c 'terraform apply'",
        "chamber exec svc -- bash -c 'terraform destroy'", "TF=terraform; $TF -chdir=infra apply",
        "TF=tofu; $TF apply", "terragrunt run --all $ACTION", "tf apply", "terragrunt test",
        f"{_APPLY} --creates 5", f"ccst tf apply p --sha256 {_DIGEST} --sha {_DIGEST} --creates 0 --updates 0",
    ],
)
def test_terraform_refused_after_code_review(command: str, repo: Path) -> None:
    assert _refused(command, repo), command


@pytest.mark.parametrize(
    "command",
    [
        "terraform init -migrate-state=true", "terraform init --migrate-state", "terraform init --force-copy=true",
        "make apply-prod", "make tf-apply-prod", "make infra-apply", "npm run apply:prod",
        "npm run infra:apply", "task apply", "bun run apply", "pulumi update", "npx cdktf-cli deploy",
        "terraform state rm a.b -dry-run",
    ],
)
def test_terraform_needs_a_code_after_code_review(command: str, repo: Path) -> None:
    assert "terraform" in _kinds(command, repo) and not _refused(command, repo), command


@pytest.mark.parametrize(
    "command",
    [
        "git ls-files '*.tf' | xargs terraform fmt -check",
        "ls | xargs -I{} terraform -chdir={} validate", "terragrunt plan --working-dir test",
        "terragrunt run --all plan --queue-include-dir test", "terragrunt hclfmt test",
        "kubectl -n terraform apply -f x.yaml", "pytest tests/terraform -k apply",
        "find terraform -name apply", "cp terraform apply", "terraform init -migrate-state=false",
        "terraform state rm --dry-run a.b", "gh workflow run infra-lint.yml",
        "gh workflow run terraform-plan.yml", "make apply-patches",
        'source .env && terraform plan -out=x.tfplan && echo "next: terraform apply"',
    ],
)
def test_terraform_free_after_code_review(command: str, repo: Path) -> None:
    assert "terraform" not in _kinds(command, repo), command
