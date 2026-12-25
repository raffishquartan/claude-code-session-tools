"""Which actions of a shell command, or of a file-writing tool, the confirmation gate asks about.

``bash_hard_deny``'s scanner finds the programs a command really runs; the tables here say which of
them publish, delete cloud data, share something outward or change the gate itself. This reads
command text: it catches what an agent would plausibly type, not every way a program can act.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from cc_session_tools.lib.confirm_gate_exceptions import SHELL_KINDS
from hooks.bash_hard_deny import _LEADING_CD_RE, HookContext, _leading_cd, _scan_whole, start_command
from hooks.hard_deny_arguments import GIT_VALUE_OPTS
from hooks.hard_deny_languages import python_git_commands
from hooks.hard_deny_git import _spelled
from hooks.hard_deny_scan_types import _Scan
from hooks.shell_parse import Word

PUBLISH, CLOUD_DELETE, SHARING, GATE_CONFIG = SHELL_KINDS

_MAX_DEPTH = 3
_GIT_TIMEOUT_S = 5
_SCRIPT_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class Action:
    kind: str
    summary: str
    # For a git push: the folder it pushes from.
    folder: str | None = None


# ---------- publish: git ----------

_PUSH_VALUE_OPTS = frozenset({"-o", "--push-option", "--receive-pack", "--exec"})
_WIDE_PUSH_OPTS = {
    "--all": "every branch", "--branches": "every branch", "--mirror": "every ref",
    "--tags": "every tag", "--follow-tags": "reachable tags",
}
_VERSION_RE = re.compile(r"v?\d+\.\d+")
_PUSH_TEXT_RE = _spelled("push|send-pack")
# A program name the shell computes, told to push.
_COMPUTED_PUSH_RE = re.compile(r"""\$[^\s;|&]*["']?\s+push\b""")
_MERGE_TEXT_RE = re.compile(r"\bgh\s+(pr\s+merge|release\s+(create|upload|edit))\b")


def _git(folder: str, *args: str) -> str | None:
    """The output of a read-only git command in *folder*, or None if it fails."""
    try:
        result = subprocess.run(
            ["git", "-C", folder, *args], capture_output=True, text=True, timeout=_GIT_TIMEOUT_S
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _computed(word: Word) -> bool:
    return word.dynamic or word.has_glob or word.brace


# Words that are computed when the command runs, and always to the current branch.
_CURRENT_BRANCH_WORDS = frozenset(
    {'"$(git branch --show-current)"', '"$(git rev-parse --abbrev-ref HEAD)"'}
)


@dataclass(slots=True)
class _Line:
    """What earlier commands of the line change before a push runs."""

    # The branch a checkout or switch leads to; "" when the line moves it somewhere unknown.
    branch: str | None = None
    tags: set[str] = field(default_factory=set)

    def current(self, folder: str | None) -> str | None:
        if self.branch is not None:
            return self.branch or None
        return _git(folder, "symbolic-ref", "--short", "HEAD") if folder else None


def _switched_to(values: list[str], folder: str | None) -> str | None:
    """The branch ``git checkout``/``switch`` moves to: "" if unknown, None if it stays."""
    if "--" in values:
        return None
    for option in ("-b", "-B", "-c", "-C", "--orphan"):
        if option in values[:-1]:
            return values[values.index(option) + 1]
    operands = [v for v in values if v == "-" or not v.startswith("-")]
    if not operands:
        return None
    name = operands[0]
    if folder and _git(folder, "rev-parse", "--verify", "-q", f"refs/heads/{name}") is not None:
        return name
    if folder and os.path.exists(_join(folder, name)):
        return None
    return ""


def _push_targets(
    args: tuple[Word, ...], folder: str | None, protected: frozenset[str], from_xargs: bool, line: _Line
) -> Iterator[str]:
    """What this ``git push`` publishes that needs a code."""
    operands: list[Word] = []
    skip = has_repo_option = False
    for word in args:
        value = word.value
        if skip:
            skip = False
        elif value.startswith("--"):
            if value == "--dry-run":
                return
            name = value.split("=", 1)[0]
            has_repo_option |= name == "--repo"
            skip = value in _PUSH_VALUE_OPTS or value == "--repo"
            if name in _WIDE_PUSH_OPTS:
                yield _WIDE_PUSH_OPTS[name]
        elif value.startswith("-") and len(value) > 1:
            if "n" in value[1:].split("o", 1)[0]:
                return
            skip = value in _PUSH_VALUE_OPTS
        else:
            operands.append(word)
    if from_xargs:
        yield "refs taken from input"
        return
    current = line.current(folder)
    values: list[str] = []
    for word in operands:
        if word.raw in _CURRENT_BRANCH_WORDS and current is not None:
            values.append(current)
        elif _computed(word):
            yield "a destination worked out when it runs"
            return
        else:
            values.append(word.value)
    remote = "" if has_repo_option else (values[0] if values else "")
    specs = values if has_repo_option else values[1:]
    mode = (_git(folder, "config", "--get", "push.default") if folder else None) or "simple"

    def upstream(branch: str) -> str | None:
        if folder is None or mode not in ("upstream", "tracking"):
            return None
        merge = _git(folder, "config", "--get", f"branch.{branch}.merge")
        return merge.removeprefix("refs/heads/") if merge else None

    if not specs:
        if folder is None or current is None:
            yield "the current branch, which the gate cannot work out"
            return
        if mode == "matching":
            yield "every matching branch (push.default)"
        if _git(folder, "config", "--get", "push.followTags") == "true":
            yield "reachable tags (push.followTags)"
        if _git(folder, "config", "--get-regexp", r"^remote\..*\.(push|mirror)$") is not None:
            yield "refs set by remote configuration"
        for branch in {current, upstream(current) or current} & protected:
            yield f"branch {branch}"
        return

    previous = ""
    for spec in specs:
        if previous == "tag" or spec == "tag":
            previous = spec
            yield "a tag"
            continue
        previous = spec
        source, colon, target = spec.lstrip("+").partition(":")
        if not colon:
            target = source
            if target in ("HEAD", "@"):
                if current is None:
                    yield "the current branch, which the gate cannot work out"
                    continue
                target = current
            target = upstream(target) or target
        elif not target:
            yield "every matching branch" if not source else f"ref {source}"
            continue
        branch = target.removeprefix("refs/heads/")
        if "*" in target:
            yield "every ref matching a pattern"
        elif branch in protected:
            yield f"branch {branch} of {remote or 'the default remote'}"
        elif target.startswith("refs/tags/") or _VERSION_RE.match(branch) or branch in line.tags or (
            folder and _git(folder, "rev-parse", "--verify", "-q", f"refs/tags/{branch}") is not None
        ):
            yield f"tag {branch.removeprefix('refs/tags/')}"


def _git_actions(
    args: tuple[Word, ...], folder: str | None, protected: frozenset[str], from_xargs: bool, line: _Line
) -> Iterator[Action]:
    i = 0
    aliases: dict[str, str] = {}
    while i < len(args) and args[i].value.startswith("-"):
        option = args[i].value
        following = args[i + 1] if i + 1 < len(args) else None
        if option == "-C" and following is not None:
            folder = None if _computed(following) else _join(folder, following.value)
        elif option.startswith(("--git-dir", "--work-tree")):
            folder = None
        elif option == "-c" and following is not None:
            key, _, value = following.value.partition("=")
            if key.lower() == "core.hookspath":
                yield Action(GATE_CONFIG, "runs git with other hooks")
            if key.startswith("alias."):
                aliases[key.removeprefix("alias.")] = value
        i += 2 if option in GIT_VALUE_OPTS else 1
    if i >= len(args):
        return
    subcommand, rest = args[i].value, args[i + 1:]
    values = [w.value for w in rest]

    if subcommand in ("checkout", "switch"):
        moved = _switched_to(values, folder)
        line.branch = line.branch if moved is None else moved
        return
    if subcommand == "branch" and {"-m", "-M"} & set(values):
        line.branch = _operands(values, frozenset())[-1:][0] if _operands(values, frozenset()) else ""
        return
    if subcommand == "tag" and not {"-l", "--list", "-d", "--delete", "-v"} & set(values):
        line.tags.update(_operands(values, frozenset({"-m", "-F", "-u"}))[:1])
        return
    if subcommand == "config":
        keys = [k for k, v in enumerate(values) if v.lower() == "core.hookspath"]
        if keys and (keys[0] + 1 < len(values) or "--unset" in values) and "--get" not in values:
            yield Action(GATE_CONFIG, "changes which git hooks run")
        return
    if subcommand == "push":
        if "--no-verify" in values:
            yield Action(GATE_CONFIG, "skips the git push hooks")
        for target in _push_targets(rest, folder, protected, from_xargs, line):
            yield Action(PUBLISH, f"git push of {target}", folder)
        return
    if subcommand == "send-pack":
        yield Action(PUBLISH, "git send-pack")
        return
    alias = aliases.get(subcommand) or _git(folder or "/", "config", "--get", f"alias.{subcommand}")
    if alias and "push" in alias:
        yield Action(PUBLISH, f"git alias {subcommand!r}, which pushes")


# ---------- publish and sharing: gh ----------

_GH_VALUE_OPTS = frozenset({"-R", "--repo", "--hostname"})
_GH_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_GH_FIELD_OPTS = frozenset({"-f", "-F", "--field", "--raw-field", "--input"})
_API_PUBLISH_RE = re.compile(r"/(merges|pulls/[^/]+/merge|git/refs|releases|contents|dispatches)(/|$|\?)")
_API_SHARING_RE = re.compile(
    r"/(collaborators|branches/.+/protection|rulesets|hooks|keys|teams|invitations|memberships|"
    r"transfer)(/|$|\?)"
)
_GQL_PUBLISH_RE = re.compile(r"mergePullRequest|createRef|updateRef|createCommitOnBranch|Release", re.IGNORECASE)
_GQL_SHARING_RE = re.compile(r"BranchProtection|Ruleset|Collaborator|updateRepository|Visibility", re.IGNORECASE)


def _operands(values: list[str], value_opts: frozenset[str]) -> list[str]:
    found: list[str] = []
    skip = False
    for value in values:
        if skip:
            skip = False
        elif value.startswith("-"):
            skip = value in value_opts
        else:
            found.append(value)
    return found


def _gh_api_actions(values: list[str]) -> Iterator[Action]:
    method, fields, endpoint = "", [], ""
    skip_for = ""
    for value in values:
        if skip_for:
            if skip_for in ("-X", "--method"):
                method = value.upper()
            elif skip_for in _GH_FIELD_OPTS:
                fields.append(value)
            skip_for = ""
        elif value.startswith("-"):
            name, eq, inline = value.partition("=")
            if name in ("-X", "--method") and eq:
                method = inline.upper()
            elif name.startswith("-X") and len(name) > 2:
                method = name[2:].upper()
            elif name in _GH_FIELD_OPTS and eq:
                fields.append(inline)
            elif name in _GH_FIELD_OPTS | {"-X", "--method", "-H", "--header", "-q", "--jq", "-t"}:
                skip_for = name
        elif not endpoint:
            endpoint = value
    if endpoint.endswith("graphql"):
        text = " ".join(fields)
        if "=@" in text or "--input" in values:
            yield Action(PUBLISH, "a GitHub GraphQL request read from a file")
        elif "mutation" in text:
            if _GQL_PUBLISH_RE.search(text):
                yield Action(PUBLISH, "a GitHub GraphQL merge, ref or release change")
            if _GQL_SHARING_RE.search(text):
                yield Action(SHARING, "a GitHub GraphQL access change")
        return
    if (method or ("POST" if fields else "GET")) not in _GH_METHODS:
        return
    path = f"/{endpoint.lstrip('/')}"
    if _API_PUBLISH_RE.search(path):
        yield Action(PUBLISH, f"a GitHub API change to {endpoint}")
    if _API_SHARING_RE.search(path) or any(f.startswith(("private=", "visibility=")) for f in fields):
        yield Action(SHARING, f"a GitHub API change to {endpoint}")


def _gh_actions(values: list[str]) -> Iterator[Action]:
    words = _operands(values, _GH_VALUE_OPTS)
    command = tuple(words[:2])
    if words[:1] == ["api"]:
        yield from _gh_api_actions(values[values.index("api") + 1:])
    elif command == ("pr", "merge"):
        yield Action(PUBLISH, "a pull request merge")
    elif command in (("release", "create"), ("release", "edit"), ("release", "upload")):
        yield Action(PUBLISH, f"gh release {command[1]}")
    elif command == ("workflow", "run"):
        yield Action(PUBLISH, "a workflow run, which may publish")
    elif command == ("repo", "create"):
        if "--public" in values:
            yield Action(SHARING, "creating a public repository")
        if "--push" in values:
            yield Action(PUBLISH, "creating a repository and pushing to it")
    elif command == ("repo", "edit") and any(v.startswith("--visibility") for v in values):
        yield Action(SHARING, "changing a repository's visibility")
    elif command == ("gist", "create") and {"--public", "-p"} & set(values):
        yield Action(SHARING, "creating a public gist")
    elif words[:3] == ["repo", "deploy-key", "add"]:
        yield Action(SHARING, "adding a deploy key")


# ---------- publish: package registries ----------

_PUBLISHERS = {
    "uv": "publish", "twine": "upload", "npm": "publish", "pnpm": "publish", "yarn": "publish",
    "cargo": "publish", "poetry": "publish", "gem": "push", "docker": "push",
}
# Build targets whose name says they publish.
_TASK_RUNNERS = {"make": (), "gmake": (), "just": (), "npm": ("run",), "pnpm": ("run",), "yarn": ("run",)}
_RELEASE_TARGETS = frozenset({"release", "publish", "deploy"})


# ---------- cloud ----------

_AWS_VALUE_OPTS = frozenset({
    "--profile", "--region", "--output", "--endpoint-url", "--query", "--color", "--ca-bundle",
    "--cli-read-timeout", "--cli-connect-timeout", "--cli-binary-format",
})
_AWS_DELETE_PREFIXES = ("delete-", "terminate-", "purge-", "batch-delete-", "admin-delete-", "deregister-")
_AWS_DELETE_OPS = frozenset({"schedule-key-deletion", "batch-write-item", "delete"})
_AWS_SHARING_OPS = frozenset({
    "put-bucket-acl", "put-object-acl", "put-bucket-policy", "put-public-access-block",
    "delete-public-access-block", "presign", "add-permission", "create-resource-share",
    "associate-resource-share", "create-user", "create-access-key", "update-assume-role-policy",
    "modify-snapshot-attribute", "modify-image-attribute", "modify-db-snapshot-attribute",
    "modify-db-cluster-snapshot-attribute", "put-resource-policy", "set-repository-policy",
    "create-function-url-config",
})


def _aws_actions(values: list[str]) -> Iterator[Action]:
    words = _operands(values, _AWS_VALUE_OPTS)
    if len(words) < 2:
        return
    service, operation = words[0], words[1]
    call = f"aws {service} {operation}"
    rehearsal = {"--dryrun", "--dry-run"} & set(values)
    deletes = (
        operation.startswith(_AWS_DELETE_PREFIXES) or operation in _AWS_DELETE_OPS
        or (service == "s3" and operation in ("rm", "rb"))
        or (service == "s3" and operation == "sync" and "--delete" in values)
        or (service == "s3" and operation == "mv" and words[2:3] and words[2].startswith("s3://"))
    )
    if deletes and not rehearsal:
        yield Action(CLOUD_DELETE, call)
    public = any(
        v == "--grants" or (v == "--acl" and i + 1 < len(values) and values[i + 1].startswith("public"))
        for i, v in enumerate(values)
    )
    if operation in _AWS_SHARING_OPS or public:
        yield Action(SHARING, call)


def _other_cloud_actions(name: str, values: list[str]) -> Iterator[Action]:
    words = [v for v in values if not v.startswith("-")]
    call = " ".join([name, *words[:4]])
    if name == "gcloud":
        if {"delete", "purge"} & set(words[:5]) or words[:2] == ["storage", "rm"]:
            yield Action(CLOUD_DELETE, call)
        if {"add-iam-policy-binding", "set-iam-policy", "sign-url", "signurl"} & set(words):
            yield Action(SHARING, call)
    elif name == "gsutil":
        if words[:1] in (["rm"], ["rb"]) or (words[:1] == ["rsync"] and "-d" in values):
            yield Action(CLOUD_DELETE, call)
        if words[:1] == ["signurl"] or (words[:1] in (["acl"], ["iam"]) and words[1:2] in (["set"], ["ch"])):
            yield Action(SHARING, call)
    elif name == "bq":
        if words[:1] == ["rm"]:
            yield Action(CLOUD_DELETE, call)
    elif name == "az":
        if {"delete", "purge"} & set(words):
            yield Action(CLOUD_DELETE, call)
        if words[:3] == ["role", "assignment", "create"]:
            yield Action(SHARING, call)
    elif name in ("cdk", "pulumi") and words[:1] == ["destroy"]:
        yield Action(CLOUD_DELETE, call)
    elif name == "sam" and words[:1] == ["delete"]:
        yield Action(CLOUD_DELETE, call)
    elif name in ("serverless", "sls") and words[:1] == ["remove"]:
        yield Action(CLOUD_DELETE, call)


# ---------- gate configuration ----------

_CONFIG_FILE_RE = re.compile(
    r"/\.claude/(settings(\.local)?\.json$|hooks(/|$))"
    r"|/\.config/git/hooks(/|$)"
    r"|/\.config/ccst/(gate-required\.json$|git-hooks(/|$))"
    r"|/\.local/share/claude/gate\.db"
)
# Folders that hold those files: removing or moving one takes them with it.
_CONFIG_FOLDER_RE = re.compile(r"/(\.claude|\.config/ccst|\.local/share/claude)/?$")
_CONFIG_MENTION_RE = re.compile(r"\.claude/(settings|hooks)|gate-required\.json|gate\.db|ccst/git-hooks")
_CODE_WRITES_RE = re.compile(
    r"""open\([^)]*,\s*(mode\s*=\s*)?['"][rbt]*[wax+]|write_text|write_bytes|writeFile|"""
    r"""\.unlink\(|\.rename\(|os\.replace|os\.remove|rmtree|shutil\.(copy|move)"""
)
# The ending that this package's name, current and former, shares.
_PACKAGE_ENDING = "-session-tools"


def _join(folder: str | None, path: str) -> str:
    """*path* as an absolute path; under ``/?`` when it is relative to a folder nobody knows."""
    path = os.path.expanduser(path)
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(folder or "/?", path))


def is_gate_config(path: str, folder: str | None) -> bool:
    return _CONFIG_FILE_RE.search(_join(folder, path)) is not None


def _written_paths(name: str, args: tuple[Word, ...]) -> list[str]:
    """The paths that program *name* writes, moves or removes."""
    values = [w.value for w in args]
    words = [v for v in values if not v.startswith("-")]
    if name == "mv":
        return words + _written_paths("cp", args)
    if name in ("tee", "truncate", "rm", "trash", "rmdir", "unlink", "chmod", "chown", "patch"):
        return words
    if name in ("cp", "ln", "install", "rsync"):
        # The destination, and what lands in it when it is a folder.
        into = [f"{words[-1]}/{os.path.basename(source)}" for source in words[:-1]] if words else []
        return words[-1:] + into
    if name == "dd":
        return [v.removeprefix("of=") for v in values if v.startswith("of=")]
    if name in ("sed", "gsed", "perl") and any(v.startswith(("-i", "--in-place", "-pi")) for v in values):
        return words
    return []


def _tool_change_actions(name: str, values: list[str]) -> Iterator[Action]:
    words = [v for v in values if not v.startswith("-")]
    applies = "--apply" in values
    if name == "ccst" and applies and (
        words[:2] in (["hooks", "install"], ["hooks", "uninstall"])
        or words[:1] in (["install-everything"], ["uninstall"])
    ):
        yield Action(GATE_CONFIG, f"ccst {' '.join(words[:2])} rewrites the hooks")
    removes = (name == "uv" and words[:1] == ["tool"] and words[1:2] in (["install"], ["uninstall"], ["upgrade"])) or (
        name in ("pipx", "pip") and words[:1] in (["install"], ["uninstall"], ["upgrade"])
    )
    if removes and (
        "--all" in values or any(_PACKAGE_ENDING in v for v in values) and name != "pip"
    ):
        yield Action(GATE_CONFIG, "replaces or removes the installed gate")


# ---------- the whole command ----------


def _folder_after_cd(command: str, cwd: str | None, scan: _Scan) -> str | None:
    """Where the line's commands run, or None when a ``cd`` makes that unknowable."""
    if not scan.cwd_changed:
        return cwd
    position = count = 0
    while (match := _LEADING_CD_RE.match(command, position)) is not None:
        position, count = match.end(), count + 1
    return _leading_cd(command, cwd) if count == len(scan.cwd_words) else None


def _script_text(path: str, folder: str | None) -> str | None:
    """The text of *path* when it is a shell script small enough to read."""
    file = Path(_join(folder, path))
    try:
        if not file.is_file() or file.stat().st_size > _SCRIPT_LIMIT:
            return None
        text = file.read_text(errors="replace")
    except OSError:
        return None
    first = text.split("\n", 1)[0]
    shell = file.suffix in (".sh", ".bash", ".zsh") or (first.startswith("#!") and "sh" in first)
    return text if shell else None


def _scheduled_command(name: str, values: list[str]) -> str | None:
    """The command ``ccsched add`` or ``edit`` is given to run later."""
    if name != "ccsched" or values[:1] not in (["add"], ["edit"]) or "--command" not in values:
        return None
    return " ".join(values[values.index("--command") + 1:])


def _actions(command: str, cwd: str | None, protected: frozenset[str], depth: int) -> Iterator[Action]:
    scan = _scan_whole(command, HookContext(cwd=cwd))
    folder = _folder_after_cd(command, cwd, scan)

    if scan.opaque or scan.unreadable:
        if any(r.search(command) for r in (_PUSH_TEXT_RE, _COMPUTED_PUSH_RE, _MERGE_TEXT_RE)):
            yield Action(PUBLISH, "a command the gate cannot read, which mentions a push or release")

    line = _Line()
    if any(n == "gh" and [w.value for w in a][:2] == ["pr", "checkout"] for n, a, _ in scan.argvs):
        line.branch = ""
    for args, from_xargs in scan.git_commands:
        yield from _git_actions(args, folder, protected, from_xargs, line)

    nested: list[str] = []

    for name, args, _from_xargs in scan.argvs:
        values = [w.value for w in args]
        if name == "gh":
            yield from _gh_actions(values)
        elif name == "aws":
            yield from _aws_actions(values)
        else:
            yield from _other_cloud_actions(name, values)
        if _PUBLISHERS.get(name) in _operands(values, frozenset({"-C", "--prefix", "--directory"}))[:1]:
            yield Action(PUBLISH, f"{name} {_PUBLISHERS[name]}, a package publication")
        if name in _TASK_RUNNERS:
            prefix = list(_TASK_RUNNERS[name])
            words = [v for v in values if not v.startswith("-")]
            if words[:len(prefix)] == prefix and _RELEASE_TARGETS & set(words[len(prefix):]):
                yield Action(PUBLISH, f"{name} {' '.join(words)}, which publishes by its name")
        nested += filter(None, [_scheduled_command(name, values)])
        yield from _tool_change_actions(name, values)
        if any(is_gate_config(p, folder) for p in _written_paths(name, args)) or (
            name in ("mv", "rm", "trash")
            and any(_CONFIG_FOLDER_RE.search(_join(folder, v)) for v in values if not v.startswith("-"))
        ):
            yield Action(GATE_CONFIG, f"{name} changes the gate's settings, hooks or records")

    if any(is_gate_config(w.value, folder) for w in scan.redirect_targets):
        yield Action(GATE_CONFIG, "writes to the gate's settings, hooks or records")
    if scan.runs_code and _CONFIG_MENTION_RE.search(command) and _CODE_WRITES_RE.search(command):
        yield Action(GATE_CONFIG, "runs code that writes to the gate's settings, hooks or records")

    if depth >= _MAX_DEPTH:
        return
    nested += scan.hidden_commands
    nested += filter(None, map(python_git_commands, (*scan.python_code, *scan.python_files)))
    nested += filter(None, (_script_text(e.path, folder) for e in scan.executions))
    for text in dict.fromkeys(nested):
        yield from _actions(text, folder, protected, depth + 1)


def detect_command(command: str, cwd: str | None, protected: frozenset[str]) -> list[Action]:
    """The actions of *command* that may need a code, run from *cwd*, without repeats."""
    start_command()
    return list(dict.fromkeys(_actions(command, cwd, protected, 0)))
