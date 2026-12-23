"""Calls that delete or change something on a server, for bash-hard-deny (spec:
``hooks/bash-hard-deny-remote-calls``): ``gh``, ``curl``, ``wget``, ``http`` and ``xh``.

Reads the arguments of one parsed command, so quoting, glued values and option clusters make no
difference. ``bash_hard_deny`` finds the commands, and also keeps its older patterns over the raw text.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator

GH_API_DELETE = "gh-api-delete"
GH_RELEASE_DELETE = "gh-release-delete"
GH_REPO_DELETE = "gh-repo-delete"
GH_SECRET_DELETE = "gh-secret-delete"
GH_VARIABLE_DELETE = "gh-variable-delete"
GH_ISSUE_DELETE = "gh-issue-delete"
GH_GRAPHQL_DELETE = "gh-graphql-delete"
CURL_MUTATION = "curl-mutation"
CURL_DATA = "curl-data"

_CHANGING_METHODS = frozenset({"DELETE", "POST", "PUT", "PATCH"})
_WGET_NAMES = frozenset({"wget", "wget2"})
_HTTPIE_NAMES = frozenset({"http", "https", "xh", "xhs"})
REMOTE_PROGRAMS = _WGET_NAMES | _HTTPIE_NAMES | {"gh", "curl"}

# Short options that take a value: the rest of the cluster, or the next word.
_GH_VALUE_LETTERS = "RXHfFqtp"
_GH_VALUE_OPTIONS = frozenset({"--repo", "--hostname"})
_CURL_VALUE_LETTERS = "AbcCdDeEFHKmoPQrtTuUwxXyYz"
_WGET_VALUE_LETTERS = "aABDeiIloOPQRtTUwX"
_GH_DELETES = {
    ("release", "delete"): GH_RELEASE_DELETE,
    ("release", "rm"): GH_RELEASE_DELETE,
    ("release", "delete-asset"): GH_RELEASE_DELETE,
    ("repo", "delete"): GH_REPO_DELETE,
    ("secret", "delete"): GH_SECRET_DELETE,
    ("secret", "remove"): GH_SECRET_DELETE,
    ("variable", "delete"): GH_VARIABLE_DELETE,
    ("variable", "remove"): GH_VARIABLE_DELETE,
    ("issue", "delete"): GH_ISSUE_DELETE,
}
# For text the hook does not read as commands.
GH_DELETE_RE = re.compile(
    r"\bgh\s+(?:(?:secret|variable)\s+(?:delete|remove)|(?:issue|repo)\s+delete)\b"
)

_ASK_THE_USER = "tell the user the exact command and ask them to run it in their own terminal."
USER_DELETE_MESSAGES = {
    rule: f"BLOCKED: {why} If it is still needed, {_ASK_THE_USER}"
    for rule, why in {
        GH_SECRET_DELETE: "gh secret delete removes a value that cannot be read back.",
        GH_VARIABLE_DELETE: "gh variable delete removes a setting that workflows may read.",
        GH_ISSUE_DELETE: "gh issue delete cannot be undone. Use gh issue close to end an issue.",
        GH_GRAPHQL_DELETE: "This gh api graphql call runs a mutation that deletes.",
    }.items()
}
UNPARSEABLE_DELETE_MESSAGE = (
    "BLOCKED: The command cannot be parsed and mentions a gh delete. Fix its quoting. If it is meant to "
    f"delete, {_ASK_THE_USER}"
)

# ---- GraphQL ----

_MUTATION_RE = re.compile(r"\bmutation\b")
# What can name a delete without calling one: strings, comments, the operation's name. An unclosed
# block string runs to the end, which keeps long input linear.
_COMMENT_OR_NAME = r"#[^\n]*|(?<=\bmutation)\s+\w+"
_GRAPHQL_NOISE_RE = re.compile(
    r'''"""(?:\\"""|(?!""").)*(?:"""|\Z)|"(?:\\.|[^"\\\n])*"|''' + _COMMENT_OR_NAME, re.DOTALL
)
# The same for a query still in its shell source: quotes may be the shell's, so only one where
# GraphQL has a value opens a string, and quotes may be escaped.
_SOURCE_NOISE_RE = re.compile(
    r'''[:\[,]\s*(?:(?:\\?"){3}(?:(?!(?:\\?"){3}).)*(?:(?:\\?"){3}|\Z)|\\?"(?:\\[^"]|[^"\\\n])*\\?")|'''
    + _COMMENT_OR_NAME,
    re.DOTALL,
)
# An argument of `gh api` that gives the query, and one that takes the command's own input.
_QUERY_ARGUMENT_RE = re.compile(r"(?:-[A-Za-z]*[fF]=?|--(?:raw-)?field=)?query=")
_TAKES_INPUT_RE = re.compile(r"=@(?:-|/dev/stdin|/dev/fd/0)(?![\w/])|\$\(\s*cat(?:\s+-)?\s*(?:\)|<<)")
_DELETE_FIELD_RE = re.compile(r"(?<![\w$])delete\w*\s*\(")


def _graphql_deletes(document: str, noise_re: re.Pattern[str] = _GRAPHQL_NOISE_RE) -> bool:
    """True if a GraphQL *document* holds a mutation and calls a field whose name starts `delete`."""
    return _MUTATION_RE.search(document) is not None and (
        _DELETE_FIELD_RE.search(noise_re.sub(" ", document)) is not None
    )


def _graphql_input(text: str) -> str:
    """The query in *text* if it is a JSON request body, else *text* itself. An expansion the body
    holds, or an escaped `$` of a heredoc, does not stop it being read."""
    try:
        body = json.loads(text.replace("\\$", "$"), strict=False)
    except (ValueError, RecursionError):
        return text
    query = body.get("query") if isinstance(body, dict) else None
    return query if isinstance(query, str) else ""


def _options(
    values: list[str], value_letters: str, value_options: frozenset[str] = frozenset()
) -> Iterator[tuple[str, str]]:
    """Each option with its value, and each operand as ``("", operand)``. The word after a long
    option is given as its value and, unless the option is in *value_options*, also read on its own:
    only some long options take a value."""
    i = 0
    while i < len(values):
        word = values[i]
        following = values[i + 1] if i + 1 < len(values) else ""
        i += 1
        if word == "--":
            yield from (("", v) for v in values[i:])
            return
        if word.startswith("--"):
            name, eq, inline = word.partition("=")
            yield name, inline if eq else following
            i += not eq and name in value_options
        elif word.startswith("-") and len(word) > 1:
            for k, letter in enumerate(word[1:], start=2):
                if letter in value_letters:
                    if k == len(word):
                        i += 1
                    yield f"-{letter}", word[k:] or following
                    break
                yield f"-{letter}", ""
        else:
            yield "", word


def _changes(method: str) -> bool:
    return method.strip().upper() in _CHANGING_METHODS


def _gh(values: list[str], stdin: list[str], expanded: list[tuple[str, str]]) -> str | None:
    operands: list[str] = []
    documents: list[str] = []
    others: list[str] = []  # values that are not the query
    options: set[str] = set()
    deletes = False
    for name, value in _options(values, _GH_VALUE_LETTERS, _GH_VALUE_OPTIONS):
        if name:
            options.add(name)
            field, eq, document = value.removeprefix("=").partition("=")
            if field == "query" and eq:
                documents.append(document)
            else:
                others.append(value)
            deletes = deletes or (
                name in ("-X", "--method") and value.removeprefix("=").strip().upper() == "DELETE"
            )
        else:
            operands.append(value)
    if operands[:1] == ["api"]:
        if deletes:
            return GH_API_DELETE
        if all(o.rsplit("/", 1)[-1] != "graphql" for o in operands[1:]):
            return None
        sources = [raw for value, raw in expanded if _QUERY_ARGUMENT_RE.match(value)]
        # The input is the query, or a body holding it, unless another field takes it.
        others += (raw for value, raw in expanded if not _QUERY_ARGUMENT_RE.match(value))
        if not any(map(_TAKES_INPUT_RE.search, others)):
            documents += map(_graphql_input, stdin)
        if any(map(_graphql_deletes, documents)) or any(
            _graphql_deletes(source, _SOURCE_NOISE_RE) for source in sources
        ):
            return GH_GRAPHQL_DELETE
        return None
    # `--help=0` and the like turn the help off.
    if options and options <= {"--help", "-h"} and not any(v.startswith("--help=") for v in values):
        return None  # prints the usage text
    return _GH_DELETES.get((operands[0], operands[1])) if len(operands) > 1 else None


def _curl(values: list[str]) -> str | None:
    sends = data = get = False
    for name, value in _options(values, _CURL_VALUE_LETTERS):
        # Versions of curl differ in accepting the start of a long option.
        if name == "-X" or (name.startswith("--req") and "--request".startswith(name)):
            if _changes(value):
                return CURL_MUTATION
        elif name == "-d" or name.startswith(("--dat", "--js")):
            data = True
        elif name in ("-F", "-T") or (
            name.startswith(("--for", "--upload-fi")) and name != "--form-escape"
        ):
            sends = True
        elif name in ("-G", "--get"):
            get = True  # the data goes into the address
        elif name in ("-:", "--next"):
            sends = sends or (data and not get)
            data = get = False
    return CURL_DATA if sends or (data and not get) else None


def _wget(values: list[str]) -> str | None:
    sends = False
    for name, value in _options(values, _WGET_VALUE_LETTERS):
        # wget accepts any unambiguous start of a long option.
        if len(name) >= len("--me") and "--method".startswith(name) and _changes(value):
            return CURL_MUTATION
        sends = sends or name.startswith("--post")
    return CURL_DATA if sends else None


def _httpie(values: list[str]) -> str | None:
    """``http [options] [METHOD] URL [items]``: no address or item is a bare method name."""
    return CURL_MUTATION if any(not n and _changes(v) for n, v in _options(values, "")) else None


def remote_call(
    name: str, values: list[str], stdin: list[str], expanded: list[tuple[str, str]]
) -> str | None:
    """The rule that refuses the program *name* with the arguments *values*, or None. *stdin* is what
    the line spells out of its input, *expanded* the value and source of each argument that holds an
    expansion."""
    if name == "gh":
        return _gh(values, stdin, expanded)
    if name == "curl":
        return _curl(values)
    return _wget(values) if name in _WGET_NAMES else _httpie(values)
