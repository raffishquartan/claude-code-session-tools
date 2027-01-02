"""Which actions of a shell command, or of a file-writing tool, the confirmation gate asks about.

``bash_hard_deny``'s scanner finds the programs a command really runs; the tables here say which of
them publish, delete cloud data, share something outward or change the gate itself. This reads
command text: it catches what an agent would plausibly type, not every way a program can act.
"""
from __future__ import annotations

import functools
import hashlib
import itertools
import os
import re
import shlex
import subprocess
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from cc_session_tools.lib.confirm_gate_exceptions import SHELL_KINDS
from hooks import gate_ledger, overwrite
from hooks.bash_hard_deny import HookContext, _scan_whole, start_command
from hooks.hard_deny_arguments import GIT_VALUE_OPTS
from hooks.hard_deny_git import _spelled
from hooks.hard_deny_languages import python_git_commands
from hooks.hard_deny_scan_types import _Scan
from hooks.known_values import known_values
from hooks.shell_parse import DYNAMIC, ShellParseError, SimpleCommand, Word, split_commands

PUBLISH, CLOUD_DELETE, SHARING, GATE_CONFIG, TERRAFORM, OVERWRITE = SHELL_KINDS

# How deep scripts and commands other programs run are followed.
_MAX_DEPTH = 3
_GIT_TIMEOUT_S = 2
# For all of one command: well inside the hook's timeout.
_GIT_BUDGET_S = 5.0
_SCRIPT_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class Action:
    kind: str
    summary: str
    # For a git push: the folder it pushes from.
    folder: str | None = None
    # Each script file the action was found in, with a fingerprint of its content.
    scripts: tuple[str, ...] = ()
    # No code unlocks it.
    refused: bool = False
    # For `ccst tf apply`: the plan file's digest.
    tf_digest: str = ""
    # For an overwrite: each file whose content would be lost, and why.
    files: tuple[tuple[str, str], ...] = ()


# ---------- git queries ----------

_git_deadline = [0.0]


@functools.lru_cache(maxsize=None)
def _git(folder: str, *args: str) -> str | None:
    """The output of a read-only git command in *folder*, or None if it fails."""
    if time.monotonic() > _git_deadline[0]:
        raise TimeoutError("too many git queries for one command")
    # A query that times out raises: an unanswered question must not read as "nothing there".
    try:
        result = subprocess.run(
            ["git", "-C", folder, *args], capture_output=True, text=True, timeout=_GIT_TIMEOUT_S
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError("git did not answer in time") from e
    except (OSError, ValueError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def fresh_git() -> overwrite.Git:
    """The git query function, with a new cache and time budget, for one call of the gate."""
    _git.cache_clear()
    _git_deadline[0] = time.monotonic() + _GIT_BUDGET_S
    return _git


def _aliases(folder: str | None) -> dict[str, str]:
    listed = _git(folder or "/", "config", "--get-regexp", r"^alias\.") or ""
    pairs = (line.partition(" ") for line in listed.splitlines())
    return {key.removeprefix("alias."): value for key, _, value in pairs}


# ---------- arguments ----------


def _computed(word: Word) -> bool:
    return word.dynamic or word.has_glob or word.brace


def _operands(values: list[str], value_opts: frozenset[str]) -> list[str]:
    """The words that are not options, or values of the options in *value_opts*."""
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


def _short_flag(value: str, letter: str) -> bool:
    return value.startswith("-") and not value.startswith("--") and letter in value[1:]


def _join(folder: str | None, path: str) -> str:
    """*path* as an absolute path; under ``/?`` when it is relative to a folder nobody knows."""
    path = os.path.expanduser(path)
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(folder or "/?", path))


# ---------- publish: git ----------

_PUSH_VALUE_OPTS = frozenset({"-o", "--push-option", "--receive-pack", "--exec"})
_WIDE_PUSH_OPTS = {
    "--all": "every branch", "--branches": "every branch", "--mirror": "every ref",
    "--tags": "every tag", "--follow-tags": "reachable tags",
}
# Long options that rewrite, remove or publish more than a branch; git accepts them shortened.
_DESTRUCTIVE_PUSH_OPTS = ("--force", "--force-with-lease", "--delete", "--prune", "--mirror", "--tags", "--follow-tags")
_TAG_VALUE_OPTS = frozenset({"--message", "--file", "--local-user"})
_VERSION_RE = re.compile(r"v?\d+\.\d+")
_PUSH_TEXT_RE = _spelled("push|send-pack")
# A program name the shell computes, told to push.
_COMPUTED_PUSH_RE = re.compile(r"""\$[^\s;|&]*["']?\s+push\b""")
_MERGE_TEXT_RE = re.compile(r"\bgh\s+(pr\s+merge|release\s+(create|upload|edit))\b")
# A push or pull request merge standing as its own command, which the gate has read in full.
_PLAIN_UPDATE_RE = re.compile(
    r"""(^|[;&|\n]\s*)(?:git\s+(?:-C\s+\S+\s+)?push|gh\s+pr\s+merge)\b"""
    r"""(?:[^;&|\n"'$`]|"[^"$`]*"|'[^']*')*(?=$|[;&|\n])"""
)
# Environment that moves git to another repository or configuration.
_GIT_ENV_RE = re.compile(r"\bGIT_(?:CONFIG\w*|DIR)=")
# Words computed when the command runs, and always to the current branch.
_CURRENT_BRANCH_WORDS = frozenset(
    quote + command + quote
    for quote in ("", '"')
    for command in ("$(git branch --show-current)", "$(git rev-parse --abbrev-ref HEAD)")
)


@dataclass(slots=True)
class _Line:
    """What earlier commands of the line change before a push runs."""

    # The branch a checkout or switch leads to, by repository; "" when it cannot be known.
    branches: dict[str | None, str] = field(default_factory=dict)
    tags: set[str] = field(default_factory=set)
    # Whether the line changes push or remote settings, so what a later push sends is unknown.
    reconfigured: bool = False

    @staticmethod
    def repository(folder: str | None) -> str | None:
        return (_git(folder, "rev-parse", "--show-toplevel") or folder) if folder else None

    def current(self, folder: str | None) -> str | None:
        key = self.repository(folder)
        if key in self.branches:
            return self.branches[key] or None
        return _git(folder, "symbolic-ref", "--short", "HEAD") if folder else None


def _switched_to(values: list[str], folder: str | None) -> str | None:
    """The branch ``git checkout``/``switch`` moves to: "" if unknown, None if it stays."""
    if "--" in values:
        return None
    for option in ("-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"):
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


def _abbreviates(word: str, option: str) -> bool:
    """Whether git would read *word* as the long *option*."""
    name = word.split("=", 1)[0]
    return len(name) > 2 and name.startswith("--") and option.startswith(name)


def _sets_push_config(values: list[str]) -> bool:
    if {"--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list"} & set(values):
        return False
    return any(re.fullmatch(r"push\.(followtags|default)|remote\..*\.(push|mirror)", v.lower()) for v in values[:-1])


def _destructive(option: str) -> bool:
    if option.startswith("--"):
        return any(_abbreviates(option, known) for known in _DESTRUCTIVE_PUSH_OPTS)
    letters = option[1:].split("o", 1)[0] if option.startswith("-") else ""
    return "f" in letters or "d" in letters


def _push_targets(
    args: tuple[Word, ...], folder: str | None, protected: frozenset[str], from_xargs: bool,
    line: _Line, settings: dict[str, str], free: bool,
) -> Iterator[str]:
    """What this ``git push`` publishes that needs a code. *settings*: its ``-c`` settings.
    With *free*, only rewriting or removing a branch, or more than a branch, needs one."""
    forced = any(_destructive(word.value) for word in args)
    # Whether a plain update of a branch needs a code.
    updates = forced or not free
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
            for wide, what in _WIDE_PUSH_OPTS.items():
                if _abbreviates(name, wide) and (updates or what != "every branch"):
                    yield what
        elif value.startswith("-") and len(value) > 1:
            if "n" in value[1:].split("o", 1)[0]:
                return
            skip = value in _PUSH_VALUE_OPTS
        else:
            operands.append(word)
    if from_xargs:
        yield "refs taken from input"
        return
    if free and folder is None:
        yield "refs from a folder the gate cannot work out"
        return
    if free and line.reconfigured:
        yield "refs set by configuration changed earlier in the line"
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

    def setting(key: str) -> str | None:
        return settings.get(key.lower()) or (_git(folder, "config", "--get", key) if folder else None)

    mode = setting("push.default") or "simple"
    follow = settings.get("push.followtags")
    if follow is None:
        follow = folder and _git(folder, "config", "--type=bool", "--get", "push.followTags")
        followed = follow == "true"
    else:
        followed = follow.lower() not in ("", "false", "no", "off", "0")
    if followed:
        yield "reachable tags (push.followTags)"

    def configured() -> bool:
        keys = r"^remote\..*\.(push|mirror)$"
        return any(re.fullmatch(keys, key) for key in settings) or bool(
            folder and _git(folder, "config", "--get-regexp", keys) is not None
        )

    def upstream(branch: str) -> str | None:
        if folder is None or mode not in ("upstream", "tracking"):
            return None
        merge = _git(folder, "config", "--get", f"branch.{branch}.merge")
        return merge.removeprefix("refs/heads/") if merge else None

    if not specs:
        if folder is None or current is None:
            yield "the current branch, which the gate cannot work out"
            return
        if mode == "matching" and updates:
            yield "every matching branch (push.default)"
        if configured():
            yield "refs set by remote configuration"
        for branch in {current, upstream(current) or current} & protected if updates else ():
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
        # git also maps a ref named alone through ``remote.<name>.push``.
        if free and not colon and configured():
            yield "refs set by remote configuration"
        # A ``+`` forces this ref, and nothing before the colon deletes it.
        needed = updates or spec.startswith("+") or bool(colon and not source and target)
        if not colon:
            target = source
            if target in ("HEAD", "@"):
                if current is None:
                    yield "the current branch, which the gate cannot work out"
                    continue
                target = current
            target = upstream(target) or target
        elif not target:
            if source:
                yield f"ref {source}"
            elif needed:
                yield "every matching branch"
            continue
        # git takes ``heads/x`` and ``tags/x`` as well as the full names.
        name = target.removeprefix("refs/")
        branch = name.removeprefix("heads/")
        if "*" in target:
            yield "every ref matching a pattern"
        elif branch in protected:
            if needed:
                yield f"branch {branch} of {remote or 'the default remote'}"
        elif name.startswith("tags/") or _VERSION_RE.match(branch) or branch in line.tags or (
            folder and _git(folder, "rev-parse", "--verify", "-q", f"refs/tags/{branch}") is not None
        ):
            yield f"tag {name.removeprefix('tags/')}"


def _tag_created(values: list[str]) -> str | None:
    """The name ``git tag`` creates, or None."""
    if {"-l", "--list", "-d", "--delete", "-v"} & set(values):
        return None
    skip = False
    for value in values:
        if skip:
            skip = False
        elif value.startswith("-"):
            # `-am` ends in an option that takes the next word.
            skip = value in _TAG_VALUE_OPTS or (not value.startswith("--") and value[-1] in "mFu")
        else:
            return value
    return None


def _changes_hooks_path(values: list[str]) -> bool:
    keys = [k for k, v in enumerate(values) if v.lower() == "core.hookspath"]
    if not keys or {"--get", "--get-all", "get"} & set(values):
        return False
    return keys[0] + 1 < len(values) or bool({"--unset", "--unset-all", "unset"} & set(values))


def _git_actions(
    args: tuple[Word, ...], folder: str | None, protected: frozenset[str], from_xargs: bool, line: _Line,
    free: bool,
) -> Iterator[Action]:
    i = 0
    settings: dict[str, str] = {}
    while i < len(args) and args[i].value.startswith("-"):
        option = args[i].value
        following = args[i + 1] if i + 1 < len(args) else None
        if option == "-C" and following is not None:
            folder = None if _computed(following) else _join(folder, following.value)
        elif option.startswith("--config-env"):
            line.reconfigured = True
        elif option.startswith(("--git-dir", "--work-tree")):
            folder = None
        elif option == "-c" and following is not None:
            key, separator, value = following.value.partition("=")
            # A setting given with no value is true; with an empty one it is false.
            settings[key.lower()] = value if separator else "true"
            if key.lower() == "core.hookspath":
                yield Action(GATE_CONFIG, "runs git with other hooks")
        i += 2 if option in GIT_VALUE_OPTS else 1
    if i >= len(args):
        return
    subcommand, rest = args[i].value, args[i + 1:]
    values = [w.value for w in rest]

    if subcommand in ("checkout", "switch"):
        moved = _switched_to(values, folder)
        if moved is not None:
            line.branches[line.repository(folder)] = moved
    elif subcommand == "branch" and {"-m", "-M"} & set(values):
        names = _operands(values, frozenset())
        line.branches[line.repository(folder)] = names[-1] if names else ""
    elif subcommand == "tag":
        tagged = _tag_created(values)
        if tagged:
            line.tags.add(tagged)
    elif subcommand == "remote" and any(v.startswith("--mirror") for v in values):
        line.reconfigured = True
    elif subcommand == "config":
        line.reconfigured |= _sets_push_config(values)
        if _changes_hooks_path(values):
            yield Action(GATE_CONFIG, "changes which git hooks run")
    elif subcommand == "push":
        if any(_abbreviates(v, "--no-verify") and v.startswith("--no-veri") for v in values):
            yield Action(GATE_CONFIG, "skips the git push hooks")
            if free:
                yield Action(PUBLISH, "git push that skips the push hook", folder)
        elif free and "core.hookspath" in settings:
            yield Action(PUBLISH, "git push that skips the push hook", folder)

        def targets(free_pushes: bool) -> list[str]:
            return list(_push_targets(rest, folder, protected, from_xargs, line, settings, free_pushes))

        found = targets(free)
        # Freeing pushes must never ask where the default would not.
        if free and found and not targets(False):
            found = []
        for target in found:
            yield Action(PUBLISH, f"git push of {target}", folder)
    elif subcommand == "send-pack":
        yield Action(PUBLISH, "git send-pack", folder)
    else:
        alias = settings.get(f"alias.{subcommand}") or _aliases(folder).get(subcommand)
        if alias and "push" in alias:
            yield Action(PUBLISH, f"git alias {subcommand!r}, which pushes", folder)


# ---------- publish and sharing: gh ----------

_GH_GLOBAL_VALUE_OPTS = frozenset({"-R", "--repo", "--hostname"})
_GH_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_GH_FIELD_OPTS = frozenset({"-f", "-F", "--field", "--raw-field", "--input"})
_GH_API_VALUE_OPTS = frozenset(
    {"-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache", "-p",
     "--preview"}
)
_API_PUBLISH_RE = re.compile(r"/(merges|pulls/[^/]+/merge|git/refs|releases|contents|dispatches)(/|$|\?)")
_API_SHARING_RE = re.compile(
    r"/(collaborators|branches/.+/protection|rulesets|hooks|keys|teams|invitations|memberships|"
    r"transfer)(/|$|\?)"
)
# What only moves a branch forward, and what names, removes or publishes something.
_GQL_BRANCH_RE = re.compile(r"mergePullRequest|createCommitOnBranch", re.IGNORECASE)
_GQL_REF_RE = re.compile(r"createRef|updateRef|deleteRef|Release", re.IGNORECASE)
# The API changes that only move a branch forward; anything else published still needs a code.
_API_BRANCH_RE = re.compile(r"/repos/[^/]+/[^/]+/(merges|pulls/[^/]+/merge|contents)(/|$|\?)")
_GQL_SHARING_RE = re.compile(r"BranchProtection|Ruleset|Collaborator|updateRepository|Visibility", re.IGNORECASE)
_PUBLISHING_NAME_RE = re.compile(r"release|publish|deploy", re.IGNORECASE)


def _gh_api_actions(args: tuple[Word, ...], command: str, free: bool) -> Iterator[Action]:
    method, fields, endpoint = "", [], None
    skip_for = ""
    for word in args:
        value = word.value
        name, eq, inline = value.partition("=")
        if skip_for:
            if skip_for in ("-X", "--method"):
                method = value.upper()
            elif skip_for in _GH_FIELD_OPTS:
                fields.append((value, word))
            skip_for = ""
        elif value[:2] in ("-f", "-F") and len(value) > 2:
            fields.append((value[2:], word))
        elif value.startswith("-X") and len(value) > 2:
            method = value[2:].lstrip("=").upper()
        elif name == "--method" and eq:
            method = inline.upper()
        elif name in _GH_FIELD_OPTS and eq:
            fields.append((f"@{inline}" if name == "--input" else inline, word))
        elif value in _GH_FIELD_OPTS | _GH_API_VALUE_OPTS:
            skip_for = value
        elif not value.startswith("-") and endpoint is None:
            endpoint = word
    if endpoint is None:
        return
    text = " ".join(value for value, _ in fields)
    if endpoint.value.endswith("graphql"):
        unseen = any(
            word.dynamic and value.startswith("query=") and (
                "mutation" in command or "`" in word.raw or ("$(" in word.raw and "<<" not in word.raw)
            )
            for value, word in fields
        )
        if unseen or "=@" in text or any(w.value.startswith("--input") for w in args):
            yield Action(PUBLISH, "a GitHub GraphQL request the gate cannot see")
        elif "mutation" in text:
            if _GQL_REF_RE.search(text) or (not free and _GQL_BRANCH_RE.search(text)):
                yield Action(PUBLISH, "a GitHub GraphQL merge, ref or release change")
            if _GQL_SHARING_RE.search(text):
                yield Action(SHARING, "a GitHub GraphQL access change")
        return
    if (method or ("POST" if fields else "GET")) not in _GH_METHODS:
        return
    path = f"/{endpoint.value.lstrip('/')}"
    if endpoint.dynamic:
        yield Action(PUBLISH, "a GitHub API change to an address worked out when it runs")
    if _API_PUBLISH_RE.search(path) and not (free and _API_BRANCH_RE.search(path)):
        yield Action(PUBLISH, f"a GitHub API change to {endpoint.value}")
    widens = any(
        value == "private=false" or (value.startswith("visibility=") and value != "visibility=private")
        for value, _ in fields
    )
    if _API_SHARING_RE.search(path) or widens:
        yield Action(SHARING, f"a GitHub API change to {endpoint.value}")


def _gh_actions(args: tuple[Word, ...], command: str, free: bool) -> Iterator[Action]:
    values = [w.value for w in args]
    words = _operands(values, _GH_GLOBAL_VALUE_OPTS)
    if words[:1] == ["api"]:
        yield from _gh_api_actions(args[values.index("api") + 1:], command, free)
        return
    flags = set(values)
    if flags & {"--help", "-h"}:
        return
    subcommand = tuple(words[:2])
    if subcommand == ("pr", "merge"):
        # --admin merges past the server's branch rules.
        if "--disable-auto" not in flags and (
            not free or any(v == "--admin" or v.startswith("--admin=") for v in values)
        ):
            yield Action(PUBLISH, "a pull request merge")
    elif subcommand in (("release", "create"), ("release", "edit"), ("release", "upload")):
        yield Action(PUBLISH, f"gh release {subcommand[1]}")
    elif subcommand == ("workflow", "run"):
        # A workflow given by number, or chosen at a prompt, may be any of them.
        workflow = words[2] if len(words) > 2 else ""
        if not workflow or workflow.isdigit() or _PUBLISHING_NAME_RE.search(workflow):
            yield Action(PUBLISH, "a workflow run that may publish")
    elif subcommand == ("repo", "create"):
        if {"--public", "--public=true"} & flags:
            yield Action(SHARING, "creating a public repository")
        if "--push" in flags:
            yield Action(PUBLISH, "creating a repository and pushing to it")
    elif subcommand == ("repo", "sync") and len(words) > 2 and (
        not free or any(v.startswith("--force") for v in values)
    ):
        yield Action(PUBLISH, "updating a branch on GitHub (gh repo sync)")
    elif subcommand == ("repo", "edit") and any(v.startswith("--visibility") for v in values):
        yield Action(SHARING, "changing a repository's visibility")
    elif subcommand == ("gist", "create"):
        # A secret gist is still readable by anyone with its address.
        yield Action(SHARING, "creating a gist")
    elif words[:3] == ["repo", "deploy-key", "add"]:
        yield Action(SHARING, "adding a deploy key")


# ---------- value options by program ----------

# Options that take the next word, so that the word is not read as a subcommand.
_VALUE_OPTS = {
    name: frozenset(options.split()) for name, options in {
        "az": "--subscription --output -o --resource-group -g --name -n --query",
        "bq": "--project_id --location --dataset_id --format --apilog",
        "cargo": "--manifest-path --config --color",
        "cdk": "--app -a --profile --context -c --output -o --role-arn",
        "docker": "--context -H --host --config -l --log-level",
        "gcloud": "--project --account --configuration --format --impersonate-service-account "
                  "--verbosity --billing-project --region --zone",
        "gsutil": "-o -h -u -i",
        "just": "--justfile -f -d --working-directory",
        "make": "-C -f -I -o -W",
        "npm": "--workspace -w --prefix -C --registry --tag --access --otp",
        "pnpm": "--filter -F -C --dir",
        "poetry": "-C --directory -P --project",
        "pulumi": "-C --cwd --stack -s --color",
        "sam": "--profile --region --config-file --config-env",
        "serverless": "--stage -s --region -r --config -c --aws-profile",
        "uv": "--project --directory --python -p --config-file --cache-dir --color",
        "yarn": "--cwd",
    }.items()
}
_VALUE_OPTS["gmake"] = _VALUE_OPTS["make"]
_VALUE_OPTS["sls"] = _VALUE_OPTS["serverless"]
_PYTHON_RE = re.compile(r"(python[\d.]*|py)$")


def _words(name: str, values: list[str]) -> list[str]:
    words = _operands(values, _VALUE_OPTS.get(name, frozenset()))
    return words[1:] if name == "cargo" and words[:1] and words[0].startswith("+") else words


# ---------- publish: packages, images and build targets ----------

_PUBLISHERS = {
    "uv": ("publish",), "twine": ("upload",), "npm": ("publish",), "pnpm": ("publish",),
    "yarn": ("publish",), "cargo": ("publish",), "poetry": ("publish",), "gem": ("push",),
}
_TASK_RUNNERS = frozenset({"make", "gmake", "just", "npm", "pnpm", "yarn"})
# Build targets whose name says they publish, up to any ``:`` suffix.
_RELEASE_TARGETS = frozenset({"release", "publish", "deploy"})


def _publication_actions(name: str, values: list[str]) -> Iterator[Action]:
    if _PYTHON_RE.match(name) and "-m" in values[:-1]:
        i = values.index("-m")
        name, values = values[i + 1], values[i + 2:]
    if "--dry-run" in values:
        return
    words = _words(name, values)
    publication = Action(PUBLISH, f"{' '.join([name, *words[:2]])}, a publication")
    if tuple(words[:1]) == _PUBLISHERS.get(name) or (name == "yarn" and words[:2] == ["npm", "publish"]):
        yield publication
    elif name == "docker" and (
        words[:1] == ["push"] or words[:2] in (["image", "push"], ["compose", "push"])
        or ("--push" in values and "build" in words[:2])
    ):
        yield publication
    elif name in _TASK_RUNNERS:
        if name == "npm":
            targets = words[1:] if words[:1] == ["run"] else []
        else:
            targets = words[1:] if words[:1] == ["run"] else words
        if _RELEASE_TARGETS & {target.split(":", 1)[0] for target in targets}:
            yield Action(PUBLISH, f"{name} {' '.join(words)}, which publishes by its name")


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
    "create-function-url-config", "attach-user-policy", "attach-role-policy", "attach-group-policy",
    "put-user-policy", "put-role-policy", "put-group-policy", "add-user-to-group", "create-login-profile",
    "update-login-profile", "authorize-security-group-ingress", "put-key-policy", "create-grant",
})


def _aws_actions(values: list[str]) -> Iterator[Action]:
    words = _operands(values, _AWS_VALUE_OPTS)
    if len(words) < 2:
        return
    service, operation = words[0], words[1]
    call = f"aws {service} {operation}"
    deletes = (
        operation.startswith(_AWS_DELETE_PREFIXES) or operation in _AWS_DELETE_OPS
        or (service == "s3" and operation in ("rm", "rb"))
        or (service == "s3" and operation == "sync" and "--delete" in values)
        or (service == "s3" and operation == "mv" and words[2:3] and words[2].startswith("s3://"))
    )
    if deletes and not {"--dryrun", "--dry-run"} & set(values):
        yield Action(CLOUD_DELETE, call)
    public = any(
        v.startswith(("--grant", "--acl=public"))
        or (v == "--acl" and i + 1 < len(values) and values[i + 1].startswith("public"))
        for i, v in enumerate(values)
    )
    if operation in _AWS_SHARING_OPS or public:
        yield Action(SHARING, call)


def _other_cloud_actions(name: str, values: list[str]) -> Iterator[Action]:
    words = _words(name, values)
    call = " ".join([name, *words[:4]])
    deletes = shares = False
    if name == "gcloud":
        deletes = bool({"delete", "purge"} & set(words[:5])) or words[:2] == ["storage", "rm"]
        shares = bool({"add-iam-policy-binding", "set-iam-policy", "sign-url", "signurl"} & set(words))
        shares |= "--allow-unauthenticated" in values
    elif name == "gsutil":
        deletes = words[:1] in (["rm"], ["rb"]) or (
            words[:1] == ["rsync"] and any(_short_flag(v, "d") for v in values)
        )
        shares = words[:1] == ["signurl"] or (
            words[:1] in (["acl"], ["defacl"], ["iam"]) and words[1:2] in (["set"], ["ch"])
        )
    elif name == "bq":
        deletes = words[:1] == ["rm"]
    elif name == "az":
        deletes = bool({"delete", "purge", "delete-batch"} & set(words))
        shares = words[:3] == ["role", "assignment", "create"]
    elif name in ("cdk", "pulumi"):
        deletes = words[:1] == ["destroy"]
    elif name == "sam":
        deletes = words[:1] == ["delete"]
    elif name in ("serverless", "sls"):
        deletes = words[:1] == ["remove"]
    if deletes:
        yield Action(CLOUD_DELETE, call)
    if shares:
        yield Action(SHARING, call)


# ---------- gate configuration ----------

_CONFIG_FILE_RE = re.compile(
    r"/\.claude/(settings(\.local)?\.json$|hooks(/|$))"
    r"|/\.config/git/hooks(/|$)"
    r"|/\.config/ccst/(gate-required\.json$|git-hooks(/|$))"
    r"|/\.local/share/claude/gate\.db",
    re.IGNORECASE,  # as the usual file systems of macOS and Windows do
)
# Folders that hold those files: removing, moving or copying over one takes them with it.
_CONFIG_FOLDER_RE = re.compile(r"/(\.claude|\.config/git|\.config/ccst|\.local/share/claude)/?$", re.IGNORECASE)
_CONFIG_FOLDER_MENTION_RE = re.compile(
    r"\.claude\b|\.config/git\b|\.config/ccst\b|\.local/share/claude\b", re.IGNORECASE
)
_CONFIG_NAMES = (
    "settings.json", "settings.local.json", "hooks", "git-hooks", "gate-required.json", "gate.db", "gate.db-wal",
    "gate.db-shm", "gate.db-journal",
)
# Such a folder as a whole where a variable can get it from: an assignment, the list of a loop, or text that is printed
# or worked out in one. Elsewhere, as in `ls ~/.claude; rm $T`, it is not what the variable holds.
_CONFIG_FOLDER_GIVEN_RE = re.compile(
    r"(?:\w=[\"']?[^\s;&|]*|\bin\s[^;\n]*|\b(?:echo|printf|realpath|readlink|cd)\s[^;&|\n]*)"
    rf"(?:{_CONFIG_FOLDER_MENTION_RE.pattern})/?(?![\w./-])", re.IGNORECASE,
)
# The files named in code, where the path may be put together from parts.
_CONFIG_MENTION_RE = re.compile(
    r"""\.claude['"]?\s*[/,)]+\s*['"]?(settings|hooks)|gate-required\.json|gate\.db|ccst/git-hooks|config/git/hooks"""
)
_CODE_WRITES_RE = re.compile(
    r"""\bopen\((?:[^()]|\([^()]*\))*,\s*(?:mode\s*=\s*)?['"][rbt]*[wax+]|"""
    r"""\.open\(\s*(?:mode\s*=\s*)?['"][rbt]*[wax+]|write_text|write_bytes|writeFile|"""
    r"""\.unlink\(|\.rename\(|os\.replace|os\.remove|rmtree|shutil\.(copy|move)"""
)
# Code that changes the gate's records, through its own module or the database.
_RECORDS_CODE_RE = re.compile(
    r"\bgate_ledger\b.*\b(?:record_\w+|close_request|forget_request|take_tf_approval)\b"
    r"|\bsqlite3\b.*\bconnect\((?![^\n]*mode=ro).*gate\.db|gate\.db(?!\?mode=ro).*\bsqlite3\b.*\bconnect\(",
    re.DOTALL,
)
# The ending that this package's name, current and former, shares.
_PACKAGE_ENDING = "-session-tools"
_PACKAGE_NAME_RE = re.compile(r"""^name\s*=\s*['"][\w-]*-session-tools['"]""", re.MULTILINE)
_EVERY_WORD = frozenset({"tee", "truncate", "rm", "trash", "rmdir", "unlink", "chmod", "chown", "patch", "sponge"})
_COPIERS = frozenset({"cp", "ln", "install", "rsync", "mv"})


# Options and variables that start Claude Code without the user's own settings, so without this gate
# or with another key in it.
_CLAUDE_COMMANDS = frozenset({"claude", "claude-code", "ccd", "ccr", "ccdapi", "ccrapi", "ccp"})
_CLAUDE_VERSION_RE = re.compile(r"\d+\.\d+\.\d+")  # an installed copy is named by its version
_OWN_SETTINGS_OPTIONS = ("--settings", "--setting-sources", "--bare", "--safe-mode")
# Where a command can start or a variable be set, so that a prompt or a search naming one is left alone.
_GATE_VARIABLE_RE = re.compile(
    r"""(?:^|[;&|(\n]|-c\s*['"]|\b(?:export|declare|typeset)\s|\benv\s(?:\s*-\S+\s)*)\s*"""
    r"""(?:\w+\+?=(?:"[^"]*"|'[^']*'|[^\s"';&|])*\s+)*"""
    r"""(?:CCST_(?:CONFIRM_8DIGIT|ENFORCE_8DIGIT|GATE_|MARKERS_DIR|DATA_HOME)\w*"""
    r"""|CLAUDE_CONFIG_DIR|CLAUDE_CODE_SIMPLE|CLAUDE_CODE_SAFE_MODE|HOME|PATH)\+?="""
)


# The setup that names whom the gate believes, and the command that offers it. Both ask in a terminal, and a program can have
# one opened outside the session, by ssh or a terminal app, and give the answers there.
_PHONE_SETUP = "setup-phone"
_PHONE_SETUP_CODE_RE = re.compile(r"\bphone_setup\b|\bsetup-phone\b")
_SETUP_TEXT_RE = re.compile(r"(?<![\w/-])setup-phone(?![\w.-])|\bccst\b[\s\"',\\]+upgrade\b")
_OWN_TERMINAL_RE = re.compile(
    r"\b(?:script|expect|pexpect|unbuffer|pty|tmux|screen|zellij|dtach|abduco|socat|osascript|launchctl|systemd-run|setsid|CLAUDECODE)\b"
    r"|\benv\s+(?:-\S+\s+)*-(?:i|u|-ignore|-unset)"
)
# Programs that run what they are given outside the session, also from a file.
_ELSEWHERE = frozenset({
    "ssh", "slogin", "autossh", "mosh", "et", "open", "xdg-open", "kitty", "kitten", "wezterm", "alacritty", "ghostty", "foot", "xterm",
    "gnome-terminal", "konsole", "xdotool", "osascript", "launchctl", "systemd-run", "at", "batch", "crontab", "tmux", "screen", "zellij",
    "expect", "script", "socat", "dtach", "abduco",
})
# Programs that show, store or pass on text and never run it.
_READERS = frozenset({
    "echo", "printf", "cat", "grep", "egrep", "fgrep", "rg", "sed", "head", "tail", "less", "wc", "sort", "uniq", "cut", "tr", "tee", "diff",
    "which", "ls", "git", "gh", "ccmsg", "cd", "mkdir", "touch", "sleep", "true", "test",
})
_DOCUMENTS = (".md", ".txt", ".html", ".pdf")  # what `open` shows and does not run


def _only_reads(name: str, values: Sequence[str]) -> bool:
    if name == "ccst":
        return list(values[:1]) in (["pdata"], ["pm"])  # records hold text
    return name in _READERS and not (name == "git" and "-c" in values)  # an alias given there is a command


def _runs_setup(name: str, values: Sequence[str]) -> bool:
    """True if program *name* has the setup, or the command that offers it, in its arguments. `ccst upgrade` itself does not: below
    Claude Code it offers nothing."""
    if name == "ccst" and values[:2] == ["gate", _PHONE_SETUP]:
        return not {"-h", "--help"} & set(values)
    return not _only_reads(name, values) and _SETUP_TEXT_RE.search(" ".join(values)) is not None


def _program(command: SimpleCommand) -> tuple[str, list[str]]:
    words = [word.value for word in command.words]
    while words and (words[0] in "{(!" or re.match(r"\w+=", words[0])):
        del words[0]
    return (os.path.basename(words[0]), words[1:]) if words else ("", [])


def _given_setup(argvs: Sequence[tuple[str, tuple[Word, ...], bool]], command: str) -> bool:
    """True if a line that names the setup gives it to a program by a pipe, a here-document or a value worked out in the line."""
    if not _SETUP_TEXT_RE.search(command):
        return False
    try:
        commands = split_commands(command)
    except ShellParseError:
        return True
    piped = held = False
    for one in commands:
        name, values = _program(one)
        runs = bool(name) and name != "}" and not _only_reads(name, values)
        here = any(_SETUP_TEXT_RE.search(text) for text in (*(w.value for w in one.herestrings), *(doc.body for doc in one.heredocs)))
        if runs and (piped or here or one.stdin_redirected and held):
            return True
        # Inside a substitution or an assignment the text becomes an argument or the input of another program.
        words = " ".join(word.value for word in one.words)
        held = held or (bool(one.subshell) or not name) and (here or _SETUP_TEXT_RE.search(words) is not None)
        piped = one.terminator in ("|", "|&")
    return held and any(
        DYNAMIC in word.value and not _only_reads(name, [w.value for w in args]) for name, args, _ in argvs for word in args
    )


def _file_has_setup(name: str, path: str, folder: str | None) -> bool:
    if name == "open" and path.lower().endswith(_DOCUMENTS):
        return False
    try:
        file = Path(_join(folder, path))
        return file.is_file() and file.stat().st_size <= _SCRIPT_LIMIT and _SETUP_TEXT_RE.search(file.read_text(errors="replace")) is not None
    except (OSError, ValueError):
        return False


def _elsewhere_from_file(argvs: Sequence[tuple[str, tuple[Word, ...], bool]], command: str, folder: str | None) -> bool:
    """True if a program that runs things outside the session is on a line with a file that names the setup."""
    found = [name for name, _, _ in argvs if name in _ELSEWHERE]
    if not found:
        return False
    try:
        commands = split_commands(command)
    except ShellParseError:
        return False  # the line as a whole is looked at as unreadable
    paths = {word.value for one in commands for word in (*one.words, *(target for _, target in one.redirects))}
    return any(_file_has_setup(found[0], path, folder) for path in paths if path and DYNAMIC not in path)


def _sets_up_phone(
    argvs: Sequence[tuple[str, tuple[Word, ...], bool]], code: Sequence[str], command: str, folder: str | None,
) -> bool:
    """True if the line can run the setup of phone approval, or `ccst upgrade`, which offers it, in a terminal that is not the user's."""
    if any(_runs_setup(name, [w.value for w in args]) for name, args, _ in argvs) or any(map(_PHONE_SETUP_CODE_RE.search, code)):
        return True
    if _given_setup(argvs, command) or _elsewhere_from_file(argvs, command, folder):
        return True
    return _SETUP_TEXT_RE.search(command) is not None and _OWN_TERMINAL_RE.search(command) is not None and any(
        name == "ccst" and values[:1] == ["upgrade"] for name, args, _ in argvs for values in [[w.value for w in args]]
    )


def _starts_claude_without_gate(name: str, values: list[str], command: str) -> bool:
    program = name.split("@")[0]
    return (program in _CLAUDE_COMMANDS or _CLAUDE_VERSION_RE.fullmatch(program) is not None) and (
        any(v.split("=", 1)[0] in _OWN_SETTINGS_OPTIONS for v in values)
        or _GATE_VARIABLE_RE.search(command) is not None
    )


def is_gate_config(path: str, folder: str | None) -> bool:
    """True if *path* is one of the gate's files, by name or through a link."""
    joined = _join(folder, path)
    if _CONFIG_FILE_RE.search(joined):
        return True
    return DYNAMIC not in joined and _CONFIG_FILE_RE.search(os.path.realpath(joined)) is not None


def _written_words(name: str, args: tuple[Word, ...]) -> list[Word]:
    """The arguments naming what program *name* writes, moves or removes."""
    values = [w.value for w in args]
    words = [w for w in args if not w.value.startswith("-")]
    if name == "mv":
        return words
    if name in _EVERY_WORD:
        return words
    if name in _COPIERS:
        return words[-1:]
    if name == "dd":
        return [replace(w, value=w.value.removeprefix("of=")) for w in args if w.value.startswith("of=")]
    if name in ("sed", "gsed", "perl", "yq"):
        in_place = any(v.startswith("--in") or _short_flag(v, "i") for v in values)
        return words if in_place else []
    if name == "sqlite3":
        return [] if "-readonly" in values else words
    if name in ("curl", "wget"):
        option = ("-o", "--output") if name == "curl" else ("-O", "--output-document")
        return [args[i + 1] for i, v in enumerate(values[:-1]) if v in option]
    return []


def _writes_gate_config(written: Sequence[Word], folder: str | None, scan: _Scan) -> bool:
    """True if a written path is one of the gate's files, or cannot be known in a line that names one."""
    for word in written:
        if is_gate_config(word.value, folder):
            return True
        values = known_values(word, scan.command)
        if values is not None:
            if any(is_gate_config(value, folder) for value in values):
                return True
            continue
        if _CONFIG_MENTION_RE.search(scan.command):
            return True
        # `$D/settings.json`, where the line names a folder that $D could be, and `~/.claude/$F`.
        start, _, after = word.value.partition(DYNAMIC)
        ending = after.rpartition(DYNAMIC)[2]
        if start and DYNAMIC in word.value and _CONFIG_FOLDER_RE.search(_join(folder, start)) and _could_end_a_config_name(after, ending):
            return True
        if any(
            _CONFIG_FILE_RE.search(f"/{found}{ending}") for found in _CONFIG_FOLDER_MENTION_RE.findall(scan.command)
        ):
            return True
    return False


def _could_end_a_config_name(after: str, ending: str) -> bool:
    """True if a path into a gate folder that goes on with *after*, from its first unknown part, may be a gate file:
    it has a further folder, which may be `hooks`, or its *ending* is how the name of such a file ends."""
    return "/" in after or any(name.endswith(ending.lower()) for name in _CONFIG_NAMES)


def _file_actions(name: str, args: tuple[Word, ...], folder: str | None, scan: _Scan) -> bool:
    """True if program *name* changes one of the gate's files."""
    if _writes_gate_config(_written_words(name, args), folder, scan):
        return True
    if _may_move_gate_config(name, args, scan):
        return True
    values = [known_values(w, scan.command) or [w.value] for w in args]
    # Only a loop gives several values, and a line has one loop at most: the n-th values belong together.
    return _moves_gate_config(name, args, folder) or any(
        _moves_gate_config(
            name, tuple(replace(w, value=v[min(turn, len(v) - 1)]) for w, v in zip(args, values)), folder
        )
        for turn in range(max(map(len, values), default=0))
    )


def _may_move_gate_config(name: str, args: tuple[Word, ...], scan: _Scan) -> bool:
    """True if *name* removes or moves something unknown, or copies a gate file into it, in a line that gives a
    whole gate folder to a variable."""
    if not _CONFIG_FOLDER_GIVEN_RE.search(scan.command):
        return False
    words = [w for w in args if not w.value.startswith("-")]
    unknown = [w.value.rstrip("/").endswith(DYNAMIC) and known_values(w, scan.command) is None for w in words]
    if name in ("rm", "trash", "mv") and any(unknown if name != "mv" else unknown[:-1]):
        return True
    return name in _COPIERS and len(words) > 1 and unknown[-1] and any(
        os.path.basename(w.value.rstrip("/")).lower() in _CONFIG_NAMES or w.dynamic or w.has_glob for w in words[:-1]
    )


def _moves_gate_config(name: str, args: tuple[Word, ...], folder: str | None) -> bool:
    """True if program *name* copies over, moves or removes one of the gate's files or folders."""
    words = [w for w in args if not w.value.startswith("-")]
    if name in _COPIERS and len(words) > 1:
        destination = _join(folder, words[-1].value)
        for source in words[:-1]:
            if is_gate_config(f"{destination}/{os.path.basename(source.value)}", folder):
                return True
            # `config/`, `config/.` and `config/*` copy what is inside into the destination.
            whole = source.value.endswith(("/", "/.")) or source.has_glob
            if whole and _CONFIG_FOLDER_RE.search(destination):
                return True
    removed = words if name in ("rm", "trash") else words[:-1] if name == "mv" else []
    return any(_CONFIG_FOLDER_RE.search(_join(folder, w.value)) for w in removed)


def _this_package(path: str) -> bool:
    try:
        return _PACKAGE_NAME_RE.search(Path(path, "pyproject.toml").read_text(errors="replace")) is not None
    except OSError:
        return False


def _tool_change_actions(name: str, values: list[str], folder: str | None) -> Iterator[Action]:
    words = [v for v in values if not v.startswith("-")]
    if name == "ccst" and "--apply" in values and (
        words[:2] in (["hooks", "install"], ["hooks", "uninstall"])
        or words[:1] in (["install-everything"], ["uninstall"])
    ):
        yield Action(GATE_CONFIG, f"ccst {' '.join(words[:2])} rewrites the hooks")
    changes = ("install", "uninstall", "upgrade")
    tool = (name == "uv" and words[:1] == ["tool"] and words[1:2] != [] and words[1] in changes) or (
        name == "pipx" and words[:1] != [] and words[0] in changes
    )
    pip = name == "pip" and words[:1] != [] and words[0] in changes
    named = any(_PACKAGE_ENDING in v for v in values)
    checkout = tool and any(_this_package(_join(folder, v)) for v in words)
    if (tool and ("--all" in values or named or checkout)) or (pip and named):
        yield Action(GATE_CONFIG, "replaces or removes the installed gate")


# ---------- terraform ----------

_TF_NAMES = r"(?:terraform|tofu|terragrunt)"
_TF_RE = re.compile(_TF_NAMES + r"(?:[-_.]\d[\d.]*)?")
_TF_APPLY_TEXT_RE = re.compile(
    r"\b" + _TF_NAMES + r"\b[^\n;|&]*?(?<![-\w])(?:apply|destroy)(?![-\w.])"
)
_TF_COMPUTED_TEXT_RE = re.compile(
    r"""\$\{?\w+\}?["']?(?:\s+-\S+)*\s+(?:apply|destroy|state\s+(?:rm|mv|push))\b"""
)
_TF_NAME_TEXT_RE = re.compile(r"\b" + _TF_NAMES + r"\b")
_TF_PRINTED_RE = re.compile(r"""\b(?:echo|printf)\s+(?:"[^"$`]*"|'[^']*')""")
# `test` creates real infrastructure; `run --all` adds -auto-approve itself.
_TF_REFUSED = frozenset({"apply", "destroy", "apply-all", "destroy-all", "test"})
_TF_STATE = frozenset({"rm", "mv", "push", "replace-provider"})
_TF_CHANGES = frozenset({"force-unlock", "import", "taint", "untaint", "refresh"})
_TF_HELP = frozenset({"-help", "--help", "-h", "-version", "--version"})
# Programs for which a word naming terraform is only text.
_TF_TALKERS = frozenset(
    {"echo", "printf", "grep", "rg", "git", "man", "which", "cat", "ls", "gh", "ccsched", "ccmsg", "ccst",
     "brew", "cp", "mv", "mkdir", "touch", "find", "pytest"}
)
# `apply`, or a longer target that names infrastructure or an environment too.
_TF_TARGET_RE = re.compile(r"(?:^|[-_:])(?:apply|destroy)(?:[-_:]|$)")
_TF_TARGET_HINT_RE = re.compile(r"(?:^|[-_:])(?:tf|terraform|infra|prod|production|staging)(?:[-_:]|$)")
_TF_RUNNERS = frozenset({"make", "gmake", "just", "npm", "pnpm", "yarn", "task", "bun"})
_TF_WORKFLOW_RE = re.compile(r"terraform|tofu|apply|destroy|infra", re.IGNORECASE)
_TF_HARMLESS_WORKFLOW_RE = re.compile(r"plan|lint|validate|check", re.IGNORECASE)
_TERRAGRUNT_VALUE_OPTS = frozenset({
    "--working-dir", "--terragrunt-working-dir", "--queue-include-dir", "--queue-exclude-dir",
    "--config", "--terragrunt-config", "--log-level",
})
_APPLY_ONCE = frozenset(
    {"--sha256", "--chdir", "--program", "--creates", "--updates", "--imports", "--moves"}
)
_APPLY_FLAGS = _APPLY_ONCE | {"--destroys", "--replaces", "--forgets"}
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")


def mentions_terraform_apply(command: str) -> bool:
    return _TF_APPLY_TEXT_RE.search(_TF_PRINTED_RE.sub("", command)) is not None


def _refused(summary: str) -> Action:
    return Action(TERRAFORM, summary, refused=True)


def _runs_terraform_elsewhere(name: str, values: list[str]) -> bool:
    """True if another program is told to run terraform apply or destroy: `docker run
    hashicorp/terraform apply`, `chamber exec x -- sh -c 'terraform destroy'`."""
    if name in _TF_TALKERS or (name == "kubectl" and not {"exec", "run"} & set(values)):
        return False
    for i, value in enumerate(values):
        if i and values[i - 1] == "-c" and mentions_terraform_apply(value):
            return True
        if _TF_RE.fullmatch(os.path.basename(value.split(":", 1)[0])):
            after = [v for v in values[i + 1:] if not v.startswith("-chdir")]
            if after[:1] in (["apply"], ["destroy"]):
                return True
    return False


def _terraform_actions(name: str, args: tuple[Word, ...], from_xargs: bool) -> Iterator[Action]:
    values = [w.value for w in args]
    # The usual alias for terraform.
    if name == "tf" and _operands(values, frozenset())[:1] in (["apply"], ["destroy"]):
        yield _refused(f"tf {_operands(values, frozenset())[0]}, which changes real infrastructure")
        return
    if _TF_RE.fullmatch(name) is None:
        if _runs_terraform_elsewhere(name, values):
            yield _refused(f"{name} runs terraform apply or destroy")
        return
    # `--migrate-state=true` is `-migrate-state`.
    flags = {
        "-" + v.lstrip("-").split("=", 1)[0] for v in values if v.startswith("-") and not v.endswith("=false")
    }
    if flags & {"-help", "-h", "-version"}:
        return
    wrapper = name.startswith("terragrunt")
    value_opts = _TERRAGRUNT_VALUE_OPTS if wrapper else frozenset()
    skipped = {i + 1 for i, v in enumerate(values) if v in value_opts}
    words = [w for i, w in enumerate(args) if i not in skipped and not w.value.startswith("-")]
    computed_word = any(_computed(w) for w in (words if wrapper else words[:1]))
    if computed_word or (from_xargs and not words):
        yield _refused(f"{name} with a subcommand worked out when it runs")
        return
    plain = [w.value for w in words]
    # A wrapper's subcommand may come anywhere: `run --all apply`, `run -- apply`. A folder may
    # be called `test`, so that one counts only where the subcommand goes.
    subcommands = set(plain) - {"test"} if wrapper else set(plain[:1])
    tests = plain[:1] == ["test"] or (wrapper and plain[:2] == ["run", "test"])
    if _TF_REFUSED & subcommands or tests:
        yield _refused(f"{name} {' '.join(plain[:3])}, which changes real infrastructure")
        return
    pairs = list(zip(plain, plain[1:]))
    if not wrapper:
        pairs = pairs[:1]
    changes = (
        (any(a == "state" and b in _TF_STATE for a, b in pairs) and not _dry_run(values))
        or ("workspace", "delete") in pairs
        or bool(_TF_CHANGES & subcommands)
        or (plain[:1] == ["init"] and bool({"-migrate-state", "-force-copy"} & flags))
    )
    if not changes:
        return
    call = f"{name} {' '.join(plain[:2])}"
    if any(_computed(w) for w in args):
        yield _refused(f"{call} with arguments worked out when it runs")
    else:
        yield Action(TERRAFORM, f"{call}, which changes Terraform state")


def _dry_run(values: list[str]) -> bool:
    """True if ``state rm`` or ``mv`` only rehearses: the flag stands before the addresses."""
    after = values[values.index("state") + 2:] if "state" in values else []
    options = []
    for value in after:
        if not value.startswith("-"):
            break
        options.append(value.lstrip("-"))
    return "dry-run" in options


def _applying_target(word: str) -> bool:
    if _TF_TARGET_RE.search(word) is None:
        return False
    return word in ("apply", "destroy") or _TF_TARGET_HINT_RE.search(word) is not None


def _applying_workflow(name: str) -> bool:
    if _TF_WORKFLOW_RE.search(name) is None:
        return False
    return _TF_HARMLESS_WORKFLOW_RE.search(name) is None or re.search("apply|destroy", name) is not None


def _other_infra_actions(name: str, values: list[str]) -> Iterator[Action]:
    """Other ways to apply: other tools, build targets and remote triggers."""
    words = _words(name, values)
    applies = (
        (name == "cdktf" and words[:1] in (["deploy"], ["destroy"]))
        or (name == "npx" and words[:1] == ["cdktf-cli"] and words[1:2] in (["deploy"], ["destroy"]))
        or (name == "pulumi" and words[:1] in (["up"], ["update"]))
        or (name == "atlantis" and words[:1] == ["apply"])
        or (name in _TF_RUNNERS and any(_applying_target(w) for w in words))
        or (name == "gh" and words[:2] == ["workflow", "run"] and len(words) > 2 and _applying_workflow(words[2]))
        or (name == "gh" and words[1:2] == ["comment"] and any("atlantis apply" in v for v in values))
    )
    if applies:
        yield Action(TERRAFORM, f"{' '.join([name, *words[:3]])}, which may change infrastructure")


def _canonical_apply(command: str) -> str | None:
    """The plan digest if *command* is one ``ccst tf apply`` in the form ``ccst tf review``
    prints, so that nothing in it is computed and nothing else runs with it."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if words[:3] != ["ccst", "tf", "apply"] or shlex.join(words) != command.strip():
        return None
    flags = [w for w in words[3:] if w.startswith("--")]
    # An option given twice, or abbreviated, would let the line say something other than what runs.
    if any(f not in _APPLY_FLAGS for f in flags) or any(flags.count(f) > 1 for f in _APPLY_ONCE):
        return None
    if flags.count("--sha256") != 1 or words[-1] == "--sha256":
        return None
    digest = words[words.index("--sha256") + 1]
    return digest if _DIGEST_RE.fullmatch(digest) else None


def _runs_tf_apply(name: str, values: list[str]) -> bool:
    if _TF_HELP & set(values) or name in ("echo", "printf", "grep", "rg", "git", "gh", "ccsched", "ccmsg"):
        return False
    if name == "ccst":
        return values[:2] == ["tf", "apply"]
    for i, value in enumerate(values):
        if os.path.basename(value) == "ccst" or value.endswith("cli.ccst"):
            return values[i + 1:i + 3] == ["tf", "apply"]
    return False


# ---------- overwrite ----------

# A folder copied over another may hold any number of files.
_MAX_COPIED = 2000


def _written_over(
    scan: _Scan, folder: str | None, command: str
) -> Iterator[tuple[str, bool]]:
    """Each file the line writes over in full, with whether what it then holds is new content
    rather than a copy of another file's."""
    assigned = overwrite.assignments(command)

    def path_of(word: Word) -> str | None:
        computed = _computed(word)
        value = word.raw.replace('"', "") if computed else word.value
        return overwrite.target(folder, value, computed, assigned)

    def part_of(word: Word, start: int) -> Word:
        """The word after its first *start* characters, as in ``of=name``."""
        return replace(word, value=word.value[start:], raw=word.raw[word.raw.find("=") + 1:])

    written = list(scan.truncated_targets)
    for name, args, from_xargs in scan.argvs:
        values = [w.value for w in args]
        if from_xargs:
            continue
        if name == "truncate" or (
            name == "tee" and not any(v == "--append" or _short_flag(v, "a") for v in values)
        ):
            written += [w for i, w in enumerate(args) if not w.value.startswith("-") and values[i - 1:i] != ["-s"]]
        elif name == "dd":
            written += [part_of(w, 3) for w in args if w.value.startswith("of=")]
        elif name in ("curl", "wget", "sort"):
            written += _output_words(name, args, part_of)
        elif name in ("cp", "mv", "install", "rsync", "ln"):
            # A source nobody can know does not hide what is written over.
            filled = [(path_of(w) or "/nonexistent/unknown") if _computed(w) else w.value for w in args]
            for path in itertools.islice(overwrite.copied(name, filled, folder), _MAX_COPIED):
                yield path, False
    for path in filter(None, map(path_of, written)):
        yield path, True
    if scan.runs_code:
        for value in overwrite.code_targets(command):
            if (named := overwrite.real(folder, value)) is not None:
                yield named, True


def _output_words(
    name: str, args: tuple[Word, ...], part_of: Callable[[Word, int], Word]
) -> Iterator[Word]:
    """The arguments of ``curl``, ``wget`` or ``sort`` naming the file they write."""
    short, long = ("O", "--output-document") if name == "wget" else ("o", "--output")
    for i, word in enumerate(args):
        value = word.value
        # `-o x`, `-sSLo x`, `--output x`, `--output=x`, `-ox`.
        if value == long or (value.startswith("-") and not value.startswith("--") and value.endswith(short)):
            yield from args[i + 1:i + 2]
        elif value.startswith(f"{long}="):
            yield part_of(word, len(long) + 1)
        elif value.startswith(f"-{short}") and len(value) > 2:
            yield part_of(word, 2)


def _discards(args: tuple[Word, ...], folder: str) -> Iterator[Action]:
    """The uncommitted work one git command would throw away, run from *folder*."""
    i = 0
    while i < len(args) and args[i].value.startswith("-"):
        option = args[i].value
        if option == "-C" and i + 1 < len(args) and not _computed(args[i + 1]):
            folder = _join(folder, args[i + 1].value)
        i += 2 if option in GIT_VALUE_OPTS else 1
    if i >= len(args):
        return
    subcommand = args[i].value
    values = [w.value for w in args[i + 1:]]
    if discarded := overwrite.git_discards(subcommand, values, folder, _git):
        yield Action(
            OVERWRITE, f"git {subcommand} discards uncommitted work",
            files=tuple((p, "uncommitted changes") for p in discarded),
        )


def _candidate_folders(cwd: str | None, scan: _Scan) -> list[str]:
    """Every folder the line may run in, for a line whose ``cd`` cannot be followed."""
    found = [cwd] if cwd else []
    previous = cwd
    for word in scan.cwd_words:
        if not _computed(word):
            previous = _join(previous, word.value)
            found += [_join(cwd, word.value), previous]
    return [f for f in dict.fromkeys(found) if os.path.isdir(f)]


def _overwrite_actions(
    scan: _Scan, cwd: str | None, folder: str | None, command: str, writes: list[tuple[str, str]]
) -> Iterator[Action]:
    """What the line replaces or discards that git cannot restore. *writes* collects what to
    record: a file of new content that the line creates, and a file that stops being the
    session's own because another is copied or moved onto it."""
    known = folder is not None and not any(name == "ssh" for name, _, _ in scan.argvs)
    paths: dict[str, bool] = {}
    for candidate in [folder] if folder is not None else _candidate_folders(cwd, scan):
        for path, new in _written_over(scan, candidate, command):
            paths[path] = paths.get(path, True) and new
        for args, _ in scan.git_commands:
            yield from _discards(args, candidate)
    # A file is only taken for the session's own where the folder is certain.
    writes += [(p, "") for p, new in paths.items() if new and known and not os.path.exists(p)]
    writes += [(p, gate_ledger.DISOWN) for p, new in paths.items() if not new]
    if lost := overwrite.losses(list(paths), _git):
        yield Action(OVERWRITE, "replaces content git cannot restore", files=tuple(lost))


# ---------- the whole command ----------

# `cd DIR` at the start of a line, DIR written literally, and what ends it.
_CD_RE = re.compile(
    r"""\s*cd[ \t]+(?:"(?P<double>[^"$`\\]*)"|'(?P<single>[^']*)'"""
    r"""|(?P<bare>[^\s"'$`\\;&|<>()*?\[\]{}-][^\s"'$`\\;&|<>()*?\[\]{}]*))[ \t]*(?P<end>&&|;|\n)"""
)


def _folder_after_cd(command: str, cwd: str | None, scan: _Scan) -> str | None:
    """Where the line's commands run, or None when a ``cd`` makes that unknowable."""
    if not scan.cwd_changed:
        return cwd
    folder, position, count = cwd, 0, 0
    while (match := _CD_RE.match(command, position)) is not None:
        spelled = next(v for v in (match["double"], match["single"], match["bare"]) if v is not None)
        folder = _join(folder, spelled)
        # After `;` the line goes on even when the `cd` failed.
        if match["end"] != "&&" and not os.path.isdir(folder):
            return None
        position, count = match.end(), count + 1
    return folder if count == len(scan.cwd_words) else None


@dataclass(frozen=True, slots=True)
class _Script:
    """A shell script a command runs: its text, or None when it is too large to read."""

    label: str
    text: str | None


def _script(path: str, folder: str | None) -> _Script | None:
    file = Path(_join(folder, path))
    try:
        if not file.is_file():
            return None
        with file.open("rb") as handle:
            content = handle.read(_SCRIPT_LIMIT + 1)
    except (OSError, ValueError):
        return None
    first = content.split(b"\n", 1)[0]
    if not (file.suffix in (".sh", ".bash", ".zsh") or (first.startswith(b"#!") and b"sh" in first)):
        return None
    if len(content) > _SCRIPT_LIMIT:
        return _Script(file.name, None)
    label = f"{file.name} sha256:{hashlib.sha256(content).hexdigest()[:12]}"
    return _Script(label, content.decode(errors="replace"))


def _after(values: list[str], marker: str) -> str | None:
    """The command line spelled by the words after *marker*."""
    return shlex.join(values[values.index(marker) + 1:]) if marker in values else None


def _nested_command(name: str, values: list[str]) -> str | None:
    """A command given to a program the scanner does not read as running one."""
    if name == "ccsched" and values[:1] in (["add"], ["edit"]) and "--command" in values:
        return " ".join(values[values.index("--command") + 1:])
    if name == "aws-vault":
        return _after(values, "--")
    return None


def _actions(
    command: str, cwd: str | None, protected: frozenset[str], depth: int, writes: list[tuple[str, str]] | None,
    free: bool,
) -> Iterator[Action]:
    scan = _scan_whole(command, HookContext(cwd=cwd))
    folder = _folder_after_cd(command, cwd, scan)

    if scan.opaque or scan.unreadable:
        # A push the gate has read is judged by what it says, not by the text around it.
        # With pushes free, a readable one raises no action, so it cannot stand in for hidden text:
        # the plain pushes and merges are taken out and what is left is looked at.
        read_a_push = not free and any("push" in [w.value for w in args] for args, _ in scan.git_commands)
        patterns = [_COMPUTED_PUSH_RE, _MERGE_TEXT_RE, *([] if read_a_push else [_PUSH_TEXT_RE])]
        text = _PLAIN_UPDATE_RE.sub(r"\1", command) if free else command
        if any(r.search(text) for r in patterns):
            yield Action(PUBLISH, "a command the gate cannot read, which mentions a push or release", folder)

    if (scan.opaque or scan.unreadable) and (
        mentions_terraform_apply(command)
        or (_TF_NAME_TEXT_RE.search(command) and _TF_COMPUTED_TEXT_RE.search(command))
    ):
        yield _refused("a command the gate cannot read, which mentions terraform apply or destroy")

    line = _Line(reconfigured=bool(_GIT_ENV_RE.search(command)))
    if any(n == "gh" and [w.value for w in a][:2] == ["pr", "checkout"] for n, a, _ in scan.argvs):
        line.branches[line.repository(folder)] = ""
    for args, from_xargs in scan.git_commands:
        yield from _git_actions(args, folder, protected, from_xargs, line, free)

    nested: list[str] = []
    for name, args, from_xargs in scan.argvs:
        values = [w.value for w in args]
        if name == "gh":
            yield from _gh_actions(args, command, free)
        elif name == "aws":
            yield from _aws_actions(values)
        elif name == "chezmoi" and values[:1] == ["git"]:
            # Its repository is not the folder the line runs in.
            git_args = tuple(w for w in args[1:] if w.value != "--")
            yield from _git_actions(git_args, None, protected, False, _Line(), free)
        else:
            yield from _other_cloud_actions(name, values)
        yield from _publication_actions(name, values)
        yield from _terraform_actions(name, args, from_xargs)
        yield from _other_infra_actions(name, values)
        if _runs_tf_apply(name, values):
            digest = _canonical_apply(command) if depth == 0 else None
            if digest is None:
                yield _refused("ccst tf apply that is not alone on its line, as the review prints it")
            else:
                yield Action(TERRAFORM, "applies a reviewed Terraform plan", tf_digest=digest)
        yield from _tool_change_actions(name, values, folder)
        if _starts_claude_without_gate(name, values, command):
            yield Action(GATE_CONFIG, "starts Claude Code with other gate settings")
        if name == "ccst" and values[:1] == ["gate"] and _GATE_VARIABLE_RE.search(command):
            yield Action(GATE_CONFIG, "runs the gate's own command with other gate settings")
        if _file_actions(name, args, folder, scan):
            yield Action(GATE_CONFIG, f"{name} changes the gate's settings, hooks or records")
        nested += filter(None, [_nested_command(name, values)])

    unread = scan.runs_code or scan.opaque or scan.unreadable
    if _sets_up_phone(scan.argvs, (command if unread else "", *scan.python_code, *scan.python_files), command, folder):
        yield Action(GATE_CONFIG, "can name another service that the gate believes")
    if _writes_gate_config(scan.redirect_targets, folder, scan):
        yield Action(GATE_CONFIG, "writes to the gate's settings, hooks or records")
    if scan.runs_code and _CONFIG_MENTION_RE.search(command) and _CODE_WRITES_RE.search(command):
        yield Action(GATE_CONFIG, "runs code that writes to the gate's settings, hooks or records")
    elif any(map(_RECORDS_CODE_RE.search, (command if scan.runs_code else "", *scan.python_code, *scan.python_files))):
        yield Action(GATE_CONFIG, "runs code that changes the gate's records")

    if writes is not None:
        yield from _overwrite_actions(scan, cwd, folder, command, writes)

    if depth >= _MAX_DEPTH:
        return
    nested += scan.hidden_commands
    nested += filter(None, map(python_git_commands, (*scan.python_code, *scan.python_files)))
    for text in dict.fromkeys(nested):
        remote = any(n == "ssh" for n, _, _ in scan.argvs)
        yield from _actions(text, folder, protected, depth + 1, None if remote else writes, free)
    for path in dict.fromkeys(e.path for e in scan.executions):
        script = _script(path, folder)
        if script is None:
            continue
        if script.text is None:
            yield Action(PUBLISH, f"{script.label}, a script too large to read", folder)
            continue
        for action in _actions(script.text, folder, protected, depth + 1, None, free):
            yield replace(action, scripts=(script.label, *action.scripts))


def detect_command(
    command: str, cwd: str | None, protected: frozenset[str], writes: list[tuple[str, str]] | None = None,
    *, free_pushes: bool = False,
) -> list[Action]:
    """The actions of *command* that may need a code, run from *cwd*, without repeats. With a
    *writes* list, overwrites are looked for and what to record about its files is added."""
    start_command()
    fresh_git()
    return list(dict.fromkeys(_actions(command, cwd, protected, 0, writes, free_pushes)))
