"""Is the select-agent-model skill older than the models it gives advice about?

The Agent tool takes a family alias, so a dispatch follows new releases by itself. The advice about
which family suits which task does not. `reviewed-models.json` beside the skill records the model each
family was reviewed as; `ccst models check` compares it with the published list, and the bundled job
`agent-model-review-weekly` runs that check.

The published list is one row of a public documentation page. It is read strictly: any cell that is
not a plain model id makes the read fail, so a changed page is reported rather than half-read, and no
page text other than a model id reaches the terminal.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

from cc_session_tools.lib.update_check import USER_AGENT

SKILL_NAME = "select-agent-model"
MODELS_URL = "https://platform.claude.com/docs/en/models/overview.md"
FETCH_TIMEOUT_S = 10.0

_RECORD_PATH = Path(__file__).resolve().parent.parent / "skills" / SKILL_NAME / "reviewed-models.json"
_ID_ROW = re.compile(r"^\| Claude API ID \|(.+)\|\s*$", re.MULTILINE)
_MODEL_CELL = re.compile(r"`(claude-([a-z]+)-(\d+(?:-\d+)?))`")
_VERSION = re.compile(r"\d+(?:-\d+)?$")


class CheckExit(IntEnum):
    """1 and 2 are left out: an unhandled Python error and a usage error produce them, and the
    bundled job treats the values here as completed runs."""

    UP_TO_DATE = 0
    REVIEW_NEEDED = 3
    COULD_NOT_CHECK = 4


class ModelListError(Exception):
    """The published model list could not be fetched or read."""


@dataclass(frozen=True, slots=True)
class Record:
    reviewed_at: str
    families: dict[str, str]


def load_record() -> Record:
    data = json.loads(_RECORD_PATH.read_text())
    return Record(reviewed_at=data["reviewed_at"], families=data["families"])


def parse_model_list(page: str) -> dict[str, str]:
    """Family to model id, from the page's `Claude API ID` row."""
    row = _ID_ROW.search(page)
    if row is None:
        raise ModelListError("the page has no 'Claude API ID' row")
    published: dict[str, str] = {}
    for cell in row.group(1).split("|"):
        match = _MODEL_CELL.fullmatch(cell.strip())
        if match is None:
            raise ModelListError("the 'Claude API ID' row holds something other than a model id")
        model, family = match.group(1), match.group(2)
        if family in published:
            raise ModelListError("the 'Claude API ID' row names two models of one family")
        published[family] = model
    return published


def fetch_model_list() -> dict[str, str]:
    import httpx  # looked up through the module so tests can patch httpx.get

    try:
        reply = httpx.get(
            MODELS_URL,
            timeout=FETCH_TIMEOUT_S,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
    except (httpx.HTTPError, httpx.InvalidURL, ImportError, ValueError, OSError) as exc:
        # Beyond network errors: httpx raises the last four for a malformed proxy address, a SOCKS
        # proxy without its extra package, a proxy scheme it does not know, and a missing
        # certificate file.
        raise ModelListError(f"the request failed ({type(exc).__name__})") from exc
    if reply.status_code != 200:
        raise ModelListError(f"the page answered with status {reply.status_code}")
    return parse_model_list(reply.text)


def _version(model: str) -> tuple[int, ...]:
    match = _VERSION.search(model)
    if match is None:
        raise ValueError(f"not a model id: {model}")
    return tuple(int(part) for part in match.group().split("-"))


def differences(record: Record, published: dict[str, str]) -> list[str]:
    """One line per reason the skill needs a review; empty when it is up to date."""
    lines: list[str] = []
    for family, model in published.items():
        reviewed = record.families.get(family)
        if reviewed is None:
            lines.append(f"new family {family}: {model}")
        elif _version(model) > _version(reviewed):
            lines.append(f"{family}: {model} is out; the skill was reviewed for {reviewed}")
    lines += [
        f"{family}: {model} is no longer listed"
        for family, model in record.families.items()
        if family not in published
    ]
    return lines
