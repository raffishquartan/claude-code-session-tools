"""The committed pdata UUID migration runbook (task 6.3): it exists at the path the doctor check,
the install banner and the migration messages name, and it gives every command the migration
needs. The commands themselves are exercised in tests/pdata/test_migrate_uuid_rehearsal.py."""
from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib.doctor import pdata_uuid_migration_remedy
from cc_session_tools.lib.pdata import formats, migrate_uuid
from cc_session_tools.lib.refs import Ref

_REPO_ROOT = Path(__file__).resolve().parent.parent
_RUNBOOK = _REPO_ROOT / formats.RUNBOOK_PATH


@pytest.fixture(scope="module")
def runbook() -> str:
    return _RUNBOOK.read_text()


def test_runbook_exists_at_the_published_path() -> None:
    assert formats.RUNBOOK_PATH == "docs/pdata-uuid-migration-runbook.md"
    assert _RUNBOOK.is_file()
    assert formats.RUNBOOK_URL.endswith("/" + formats.RUNBOOK_PATH)


@pytest.mark.parametrize("command", [
    "ccst --version",
    "ccst doctor",
    "ccst doctor --all",
    "ccsched list",
    "ccsched disable pdata-sync-hourly",
    "ccsched disable pm-session-output-reconcile",
    "ccsched disable pdata-verify-all",
    "ccsched enable pdata-sync-hourly",
    "ccsched enable pm-session-output-reconcile",
    "ccsched enable pdata-verify-all",
    "ccst pdata sync-check --all-projects",
    "ccst pdata resolve --project <project>",
    "ccst pdata migrate-uuid --all-projects",
    "ccst pdata migrate-uuid --all-projects --write",
    "ccst pdata verify --all-projects",
    "ccst pdata rehydrate --project project:<project>",
    formats.LAST_FORMAT3_INSTALL_COMMAND,
    formats.UNINSTALL_CURRENT_COMMAND,
    formats.UNINSTALL_FORMAT3_COMMAND,
    f"git ls-remote --tags {formats.FORMAT3_REPOSITORY_URL} v{formats.LAST_FORMAT3_RELEASE}",
    "uv tool install claude-code-session-tools --upgrade",
    "migration-backups/pdata-<project>-pre-4.0.0-<UTC stamp>.db",
])
def test_runbook_names_each_command(runbook: str, command: str) -> None:
    assert command in runbook


@pytest.mark.parametrize("section", [
    "Step 0 - on every machine, while still on 3.x, BEFORE upgrading anything",
    "## 2. Machine order",
    "## 4. First machine",
    "## 5. Each later machine",
    "## 6. Troubleshooting",
    "## 7. Rollback",
    "## 8. Final checklist",
])
def test_runbook_has_each_section(runbook: str, section: str) -> None:
    assert section in runbook


@pytest.mark.parametrize("message", [
    "unpublished changes",
    "(fork)",
    "[NO] no `claude` session is running",
    "[NO] the database is not locked",
    "[NO] this database is the format 3 state the format 4 dump came from",
])
def test_runbook_troubleshooting_is_keyed_by_message(runbook: str, message: str) -> None:
    troubleshooting = runbook[runbook.index("## 6. Troubleshooting"):runbook.index("## 7.")]
    assert message in troubleshooting


def test_runbook_uses_hyphens_not_em_dashes(runbook: str) -> None:
    assert "\u2014" not in runbook


def test_install_banner_names_the_runbook() -> None:
    banner = "\n".join(migrate_uuid.install_banner([Ref("project", "notes")]))
    assert formats.RUNBOOK_PATH in banner


def test_doctor_remedy_names_the_runbook() -> None:
    assert formats.RUNBOOK_PATH in pdata_uuid_migration_remedy(Ref("project", "notes"))


def test_install_banner_is_empty_with_nothing_to_migrate() -> None:
    assert migrate_uuid.install_banner([]) == []


def test_install_command_is_the_tag_not_a_pypi_pin() -> None:
    assert formats.LAST_FORMAT3_INSTALL_COMMAND == (
        'uv tool install "git+https://github.com/raffishquartan/claude-code-session-tools@v3.16.2"'
    )
    assert formats.UNINSTALL_FORMAT3_COMMAND == "uv tool uninstall cc-session-tools"


def test_no_pypi_pin_of_the_old_name_anywhere() -> None:
    lib = Path(formats.__file__).parent
    for text in (
        _RUNBOOK.read_text(),
        (lib / "migrate_uuid.py").read_text(),
        (lib / "formats.py").read_text(),
    ):
        assert "cc-session-tools==" not in text


def test_runbook_quotes_the_tag_sha_and_warns_about_the_stub(runbook: str) -> None:
    assert formats.FORMAT3_TAG_SHA in runbook
    assert "never install `cc-session-tools` from PyPI" in runbook
    assert "`git` on your `PATH`" in runbook


def test_runbook_recovery_row_restores_the_current_tool(runbook: str) -> None:
    troubleshooting = runbook[runbook.index("## 6. Troubleshooting"):runbook.index("## 7.")]
    assert "uv tool install claude-code-session-tools` to restore the current tool" in troubleshooting


def _code_blocks(text: str) -> list[str]:
    return text.split("```")[1::2]


def test_every_recipe_that_installs_the_tag_exports_the_auto_sync_opt_out(runbook: str) -> None:
    blocks = [b for b in _code_blocks(runbook) if formats.LAST_FORMAT3_INSTALL_COMMAND in b]
    assert blocks
    for block in blocks:
        assert f"export {formats.NO_AUTO_SYNC_ENV}" in block
        assert block.index(formats.UNINSTALL_CURRENT_COMMAND) < block.index(
            formats.LAST_FORMAT3_INSTALL_COMMAND
        )


def test_swap_back_unsets_the_opt_out_and_runs_doctor(runbook: str) -> None:
    blocks = [b for b in _code_blocks(runbook) if formats.UNINSTALL_FORMAT3_COMMAND in b]
    assert len(blocks) == 1
    assert "unset CCST_NO_AUTO_SYNC" in blocks[0]
    assert "ccst doctor" in blocks[0]


def test_both_recipes_use_the_one_swap_subsection(runbook: str) -> None:
    assert runbook.count(formats.LAST_FORMAT3_INSTALL_COMMAND) == 1
    assert runbook.count("### Swapping to the 3.x tool") == 1
    assert runbook.count('Do "Swapping to the 3.x tool"') >= 2


def test_swap_closes_sessions_and_disables_jobs_before_the_uninstall(runbook: str) -> None:
    swap = runbook[runbook.index("### Swapping to the 3.x tool"):runbook.index("### Unpublished changes")]
    assert swap.index("Close every `claude` session") < swap.index("ccsched disable pdata-sync-hourly")
    assert swap.index("ccsched disable pdata-verify-all") < swap.index(formats.UNINSTALL_CURRENT_COMMAND)


@pytest.mark.parametrize("message", [
    migrate_uuid._reinstall_recipe(Ref("project", "notes")),
    formats._format3_only_explanation(Ref("project", "notes")),
    formats.swap_to_format3_instructions(),
])
def test_guidance_messages_use_the_constants(message: str) -> None:
    assert formats.LAST_FORMAT3_INSTALL_COMMAND in message
    assert formats.UNINSTALL_CURRENT_COMMAND in message
    assert formats.NO_AUTO_SYNC_ENV in message
    assert message.index(formats.MOVE_BACK_COMMAND) < message.index(formats.UNINSTALL_CURRENT_COMMAND) < message.index(formats.UPGRADE_COMMAND)


def test_the_swap_takes_the_records_back_first_and_forward_last(runbook: str) -> None:
    swap = runbook[runbook.index("### Swapping to the 3.x tool"):runbook.index("### Unpublished changes")]
    places = [swap.index(f"\n{command}") for command in (formats.MOVE_BACK_COMMAND, formats.UNINSTALL_CURRENT_COMMAND, "unset CCST", formats.UPGRADE_COMMAND)]
    assert places == sorted(places)


def test_swap_disables_every_ccst_job_and_swap_back_reenables_them(runbook: str) -> None:
    swap = runbook[runbook.index("### Swapping to the 3.x tool"):runbook.index("### Unpublished changes")]
    assert "ccsched list" in swap
    assert "whose command starts with `ccst`" in swap
    for job in ("session-gc-report-weekly", "telemetry-trim-weekly", "self-improvement-signals",
                "self-improvement-auto-review", "ccst-doctor-drift-weekly"):
        assert job in swap
    assert "re-enable exactly the other jobs you disabled in step 2" in swap


def test_runbook_has_the_doctor_install_synced_recovery_row(runbook: str) -> None:
    troubleshooting = runbook[runbook.index("## 6. Troubleshooting"):runbook.index("## 7.")]
    assert "`ccst doctor` FAILs `install:synced` after swapping back" in troubleshooting
    assert "Run any ordinary `ccst` command" in troubleshooting


def test_swap_message_covers_the_way_back() -> None:
    message = formats.swap_to_format3_instructions()
    for part in ("disable every scheduled `ccst` job", "unset the opt-out", "ccst doctor",
                 "re-enable the jobs you disabled"):
        assert part in message
