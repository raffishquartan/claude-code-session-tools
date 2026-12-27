"""`ccst models`: the models select-agent-model was reviewed against, compared with the published
list. Nothing here reaches the network: httpx.get is patched in every test that would use it."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import claude_md_install, model_review, update_check
from cc_session_tools.lib.model_review import ModelListError, Record

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "src" / "cc_session_tools" / "skills" / "select-agent-model" / "SKILL.md"
PRICING = ROOT / "src" / "claude_code_usage" / "data" / "pricing.json"

# Fixture values for reading and comparing; the tests of the shipped record read the record itself.
FAMILIES = {
    "fable": "claude-fable-5-2",
    "opus": "claude-opus-5-6",
    "sonnet": "claude-sonnet-5-6",
    "haiku": "claude-haiku-5-5",
}
RECORD = Record(reviewed_at="2026-12-26", families=FAMILIES)


def page(*ids: str) -> str:
    cells = " | ".join(f"`{i}`" for i in ids)
    return (
        "# Models overview\n\n| Feature | A | B |\n| :-- | :-- | :-- |\n"
        f"| Claude API ID | {cells} |\n| Claude API alias | `claude-old-1` |\n"
    )


def reply(text: str, status: int = 200) -> MagicMock:
    return MagicMock(status_code=status, text=text)


@pytest.fixture(autouse=True)
def _check_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(update_check.OPT_OUT_ENV, raising=False)


# ---------- the record ----------


def test_record_matches_the_newest_model_of_each_family_in_the_pricing_table() -> None:
    newest = json.loads(PRICING.read_text())["family_fallbacks"]
    newest.pop("mythos")  # restricted availability; not a family the Agent tool offers
    assert model_review.load_record().families == newest, (
        "the pricing table and the record name different models: review the select-agent-model "
        "skill against the new model, then update reviewed-models.json"
    )


def test_skill_names_exactly_the_recorded_models() -> None:
    named = set(re.findall(r"claude-[a-z]+-\d+(?:-\d+)?", SKILL.read_text()))
    assert named == set(model_review.load_record().families.values())


def test_record_date_is_iso() -> None:
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", model_review.load_record().reviewed_at)


# ---------- reading the page ----------


def test_parse_reads_only_the_api_id_row() -> None:
    assert model_review.parse_model_list(page(*FAMILIES.values())) == FAMILIES


@pytest.mark.parametrize(
    "text",
    [
        "",
        "# Models overview\n\nno table",
        "| Claude API ID |\n",
        page("claude-opus-5-6", "\x1b[31mclaude-sonnet-5-6"),
        page("claude-opus-5-6", "coming soon"),
        page("claude-opus-5-6", "claude-opus-5-5"),
    ],
    ids=["empty", "no-row", "no-cells", "control-characters", "not-an-id", "family-twice"],
)
def test_parse_refuses_a_page_it_cannot_read(text: str) -> None:
    with pytest.raises(ModelListError):
        model_review.parse_model_list(text)


# ---------- comparing ----------


def test_no_difference() -> None:
    assert model_review.differences(RECORD, FAMILIES) == []


@pytest.mark.parametrize(
    ("published", "words"),
    [
        ({"sonnet": "claude-sonnet-5-7"}, ("claude-sonnet-5-7", "claude-sonnet-5-6")),
        ({"opus": "claude-opus-5-10"}, ("claude-opus-5-10",)),
        ({"opus": "claude-opus-6"}, ("claude-opus-6",)),
        ({"saga": "claude-saga-1"}, ("saga", "claude-saga-1")),
    ],
    ids=["newer", "numeric", "major", "new-family"],
)
def test_a_difference_names_the_models(published: dict[str, str], words: tuple[str, ...]) -> None:
    (line,) = model_review.differences(RECORD, FAMILIES | published)
    assert all(word in line for word in words)


def test_an_older_published_model_is_not_a_difference() -> None:
    assert model_review.differences(RECORD, FAMILIES | {"opus": "claude-opus-5-5"}) == []


def test_a_family_no_longer_listed_is_a_difference() -> None:
    published = {k: v for k, v in FAMILIES.items() if k != "haiku"}
    (line,) = model_review.differences(RECORD, published)
    assert "claude-haiku-5-5" in line and "no longer listed" in line


# ---------- fetching ----------


def test_the_request_carries_only_the_generic_user_agent() -> None:
    with patch("httpx.get", return_value=reply(page(*FAMILIES.values()))) as get:
        assert model_review.fetch_model_list() == FAMILIES
    assert get.call_args.args == (model_review.MODELS_URL,)
    assert get.call_args.kwargs["headers"] == {"User-Agent": update_check.USER_AGENT}


def test_a_bad_status_is_an_error() -> None:
    with patch("httpx.get", return_value=reply("", 503)), pytest.raises(ModelListError, match="503"):
        model_review.fetch_model_list()


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("down"),
        httpx.InvalidURL("Invalid port"),
        ImportError("socksio is not installed"),
        ValueError("unknown proxy scheme"),
        FileNotFoundError("certificate file"),
    ],
    ids=["network", "proxy-address", "socks-proxy", "proxy-scheme", "certificate-file"],
)
def test_a_request_that_cannot_be_made_is_an_error(failure: Exception) -> None:
    with patch("httpx.get", side_effect=failure), pytest.raises(ModelListError, match=type(failure).__name__):
        model_review.fetch_model_list()


# ---------- the command ----------


def run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    monkeypatch.setattr(sys, "argv", ["ccst", "models", *argv])
    with pytest.raises(SystemExit) as stop:
        ccst.main()
    assert isinstance(stop.value.code, int)
    return stop.value.code


def test_status_is_offline(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    with patch("httpx.get") as get:
        assert run(monkeypatch, "status") == 0
    get.assert_not_called()
    out = capsys.readouterr().out
    record = model_review.load_record()
    assert record.reviewed_at in out
    assert all(model in out for model in record.families.values())
    assert "check: on" in out


def test_status_names_the_opt_out(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(update_check.OPT_OUT_ENV, "1")
    assert run(monkeypatch, "status") == 0
    assert update_check.OPT_OUT_ENV in capsys.readouterr().out


def test_check_up_to_date(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    current = model_review.load_record()
    with patch("httpx.get", return_value=reply(page(*current.families.values()))):
        assert run(monkeypatch, "check") == 0
    out = capsys.readouterr().out
    assert "up to date" in out and current.reviewed_at in out


def test_check_finds_a_newer_model(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    published = model_review.load_record().families | {"opus": "claude-opus-99"}
    with patch("httpx.get", return_value=reply(page(*published.values()))):
        assert run(monkeypatch, "check") == 3
    out = capsys.readouterr().out
    assert "claude-opus-99" in out and "select-agent-model" in out and update_check.UPGRADE_COMMAND in out


def test_check_that_cannot_run_says_so_on_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The job runner keeps only stdout of a run that did not crash."""
    with patch("httpx.get", return_value=reply("changed page")):
        assert run(monkeypatch, "check") == 4
    out = capsys.readouterr().out
    assert "could not check" in out and "up to date" not in out


def test_check_opted_out(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(update_check.OPT_OUT_ENV, "1")
    with patch("httpx.get") as get:
        assert run(monkeypatch, "check") == 0
    get.assert_not_called()
    assert update_check.OPT_OUT_ENV in capsys.readouterr().out


# ---------- the skill ----------


def test_skill_has_a_row_for_each_recorded_family() -> None:
    rows = re.findall(r"^\| `([a-z]+)` \| `(claude-[a-z0-9-]+)` \|", SKILL.read_text(), re.M)
    assert dict(rows) == model_review.load_record().families


def test_skill_leaves_fable_to_the_user_and_names_the_check() -> None:
    text = " ".join(SKILL.read_text().split())
    assert "only when the user asked for it or agreed to it for this task" in text
    assert "ccst models check" in text


def test_skill_applies_when_another_skill_asks_for_the_dispatch() -> None:
    text = " ".join(SKILL.read_text().split())
    assert "including one that another skill's instructions tell you to make" in text


def test_skill_description_asks_for_one_load_not_one_per_call() -> None:
    description = SKILL.read_text().split("---")[1]
    assert "before the first" in description
    assert "before every call" not in description


# ---------- the managed CLAUDE.md section that points at the skill ----------


def test_claude_md_section_asks_for_one_load_and_offers_every_family() -> None:
    text = " ".join(claude_md_install._block_text("agents").split())
    assert "before the first Agent call of a session that sets a model" in text
    assert "Do not re-derive the rubric" in text
    assert all(family.capitalize() in text for family in model_review.load_record().families)
