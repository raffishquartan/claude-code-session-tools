"""Calls that delete or change something on a server, for bash-hard-deny (spec:
``hooks/bash-hard-deny-remote-calls``): ``gh``, ``curl``, ``wget``, ``http`` and ``xh``.

Reads the arguments of one parsed command, so quoting, glued values and option clusters make no
difference. ``bash_hard_deny`` finds the commands, and also keeps its older patterns over the raw text.
"""
from __future__ import annotations

from collections.abc import Iterator

GH_API_DELETE = "gh-api-delete"
GH_RELEASE_DELETE = "gh-release-delete"
GH_REPO_DELETE = "gh-repo-delete"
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
}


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


def _gh(values: list[str]) -> str | None:
    operands: list[str] = []
    options: set[str] = set()
    deletes = False
    for name, value in _options(values, _GH_VALUE_LETTERS, _GH_VALUE_OPTIONS):
        if name:
            options.add(name)
            deletes = deletes or (
                name in ("-X", "--method") and value.removeprefix("=").strip().upper() == "DELETE"
            )
        else:
            operands.append(value)
    if operands[:1] == ["api"]:
        return GH_API_DELETE if deletes else None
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


def remote_call(name: str, values: list[str]) -> str | None:
    """The rule that refuses the program *name* with the arguments *values*, or None."""
    if name == "gh":
        return _gh(values)
    if name == "curl":
        return _curl(values)
    return _wget(values) if name in _WGET_NAMES else _httpie(values)
