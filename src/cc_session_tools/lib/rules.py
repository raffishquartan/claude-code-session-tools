from __future__ import annotations

import re
from pathlib import Path

from .levenshtein import distance
from .roots import (
    PROJ_ROOT_ENV,
    REPO_ROOT_ENV,
    RootsConfigError,
    is_strict_root,
    is_valid_session_cwd,
    load_session_roots,
    matched_session_root,
    proj_root,
    repo_root,
    strict_root_path,
)

PROJECT_NAME_STRICT_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TAG_SUFFIX_FORMAT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9-]*$")
DATE_PREFIX_RE = re.compile(r"^(\d{8})-(.*)$")
TAG_NEW_RE = re.compile(r"^(\d{8})-([a-zA-Z0-9][a-zA-Z0-9-]*)$")

__all__ = [
    "DATE_PREFIX_RE",
    "PROJECT_NAME_STRICT_RE",
    "PROJ_ROOT_ENV",
    "REPO_ROOT_ENV",
    "RootsConfigError",
    "TAG_NEW_RE",
    "TAG_SUFFIX_FORMAT_RE",
    "check_session_destination",
    "check_session_init",
    "encode_cwd",
    "encode_project_key",
    "is_strict_root",
    "is_valid_session_cwd",
    "leading_terms",
    "load_session_roots",
    "matched_session_root",
    "other_project_named",
    "proj_root",
    "repo_root",
    "strict_root_path",
    "validate_new_tag",
    "validate_strict_project_name",
    "validate_strict_tag_suffix",
    "validate_tag_suffix_no_spaces",
]


def _cwd_not_under_root_error(cwd_abs: Path, roots: list[Path], *, dst: bool = False) -> str:
    label = "destination cwd" if dst else "cwd"
    return (
        f"{label} not a direct subdirectory of any configured root:\n"
        f"  {label}:  {cwd_abs}\n"
        f"  roots: {[str(r) for r in roots]}\n"
        f"  configure via ${REPO_ROOT_ENV} and/or ${PROJ_ROOT_ENV}"
    )


def validate_strict_project_name(project_name: str) -> str:
    if not PROJECT_NAME_STRICT_RE.fullmatch(project_name):
        return (
            f"project name '{project_name}' must match [a-z0-9]+(-[a-z0-9]+)* (lowercase "
            f"letters and digits, single dashes between them; no underscores, no uppercase, "
            f"no leading, trailing or doubled dash) under the strict (PROJ) root"
        )
    return ""


def validate_strict_tag_suffix(tag_suffix: str, project_name: str) -> str:
    prefix = project_name + "-"
    if not tag_suffix.startswith(prefix):
        return (
            f"tag suffix '{tag_suffix}' must start with '{prefix}' followed by a "
            f"descriptive label (e.g. '{project_name}-config-cleanup')"
        )
    rest = tag_suffix[len(prefix):]
    if not rest or not any(c.isalnum() for c in rest):
        return (
            f"tag suffix '{tag_suffix}' must have a descriptive label after "
            f"'{prefix}' containing at least one alphanumeric character "
            f"(e.g. '{project_name}-config-cleanup')"
        )
    return ""


# How far a tag's leading terms may be from another project's name and still count as that name.
# 2 is too much for short names: "get" and "gcd" are 2 apart and look nothing alike.
OTHER_PROJECT_DISTANCE_LIMIT = 1


def leading_terms(tag: str, n_terms: int) -> str:
    """The first n_terms dash-separated terms of tag, so a project name with dashes
    (``photo-archive``) is compared against as many terms of the tag."""
    return "-".join(tag.split("-", n_terms)[:n_terms])


def other_project_named(
    tag_suffix: str, project_dir: Path, *, limit: int = OTHER_PROJECT_DISTANCE_LIMIT,
) -> str | None:
    """The project beside *project_dir* whose name the tag starts with, give or take *limit* letters: the
    closest one, the longest name when several are as close."""
    near = [
        (distance(leading_terms(tag_suffix, name.count("-") + 1), name), -len(name), name)
        for name in (p.name for p in project_dir.parent.iterdir() if p.is_dir())
        if name != project_dir.name and PROJECT_NAME_STRICT_RE.fullmatch(name)
    ]
    closest = min(near, default=None)
    return closest[2] if closest and closest[0] <= limit else None


def _other_project_error(tag_suffix: str, project_name: str, other: str) -> str:
    starts = "starts with" if f"{tag_suffix}-".startswith(f"{other}-") else "looks like it starts with"
    return (
        f"tag '{tag_suffix}' {starts} the name of another project ('{other}'), but this is "
        f"project '{project_name}'.\n"
        f"If '{tag_suffix}' is the label you want, use the tag '{project_name}-{tag_suffix}'.\n"
        f"If you meant to start a session in '{other}', start it from that project's folder."
    )


def validate_tag_suffix_no_spaces(tag_suffix: str) -> str:
    if " " in tag_suffix:
        return f"tag must not contain spaces (use dashes): {tag_suffix!r}"
    return ""


def validate_new_tag(new_tag: str, original_tag: str) -> str:
    if " " in new_tag:
        return f"new tag must not contain spaces: {new_tag!r}"
    if "_" in new_tag:
        return f"new tag must not contain underscores (use dashes): {new_tag!r}"
    if "--" in new_tag:
        return f"new tag must not contain double-dashes: {new_tag!r}"
    if new_tag.endswith("-"):
        return f"new tag must not end with a dash: {new_tag!r}"
    m = TAG_NEW_RE.match(new_tag)
    if not m:
        return (
            f"new tag must match ^YYYYMMDD-<alphanumeric-with-dashes>$ "
            f"(letters, digits, dashes; first char alphanumeric): {new_tag!r}"
        )
    orig_m = re.match(r"^(\d{8})-", original_tag)
    if not orig_m:
        return f"original tag has no YYYYMMDD- prefix to preserve: {original_tag!r}"
    if m.group(1) != orig_m.group(1):
        return (
            f"date prefix is immutable: original is {orig_m.group(1)!r}, "
            f"new is {m.group(1)!r}"
        )
    return ""


def check_session_init(
    cwd_abs: Path, tag_suffix: str, force: bool = False
) -> tuple[bool, list[str]]:
    errors: list[str] = []

    err = validate_tag_suffix_no_spaces(tag_suffix)
    if err:
        errors.append(err)

    if not force:
        try:
            roots = load_session_roots()
        except RootsConfigError as e:
            errors.append(str(e))
            return (False, errors)
        root = matched_session_root(cwd_abs, roots)
        if root is None:
            errors.append(_cwd_not_under_root_error(cwd_abs, roots))
        elif is_strict_root(root):
            project_name = cwd_abs.name
            err = validate_strict_project_name(project_name)
            if err:
                errors.append(err)
            err = validate_strict_tag_suffix(tag_suffix, project_name)
            if err:
                # `photo-` in project `photo` lacks a label; it does not name another project.
                own = tag_suffix.startswith(project_name + "-") or tag_suffix == project_name
                other = None if own else other_project_named(tag_suffix, cwd_abs)
                errors.append(_other_project_error(tag_suffix, project_name, other) if other else err)

    return (not errors, errors)


def check_session_destination(
    dst_cwd_abs: Path,
    dst_tag: str,
    src_tag: str | None,
    force: bool = False,
) -> tuple[bool, list[str]]:
    errors: list[str] = []

    if src_tag is not None and dst_tag != src_tag:
        err = validate_new_tag(dst_tag, src_tag)
        if err:
            errors.append(err)

    m = DATE_PREFIX_RE.match(dst_tag)
    tag_suffix = m.group(2) if m else dst_tag

    if not force:
        try:
            roots = load_session_roots()
        except RootsConfigError as e:
            errors.append(str(e))
            return (False, errors)
        root = matched_session_root(dst_cwd_abs, roots)
        if root is None:
            errors.append(_cwd_not_under_root_error(dst_cwd_abs, roots, dst=True))
        elif is_strict_root(root):
            project_name = dst_cwd_abs.name
            err = validate_strict_project_name(project_name)
            if err:
                errors.append(err)
            err = validate_strict_tag_suffix(tag_suffix, project_name)
            if err:
                errors.append(err)

    return (not errors, errors)


def encode_project_key(path: str) -> str:
    """Claude Code's directory-name encoding: every character that is not an ASCII letter
    or digit becomes ``-`` (so ``/``, ``.``, ``_``, spaces and punctuation all do)."""
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


def encode_cwd(abs_path: str) -> str:
    """Encode an absolute cwd into its ``~/.claude/projects/<encoded>/`` directory
    name (see ``encode_project_key``)."""
    if not abs_path.startswith("/"):
        raise ValueError(f"Expected absolute path, got {abs_path!r}")
    return encode_project_key(abs_path)
