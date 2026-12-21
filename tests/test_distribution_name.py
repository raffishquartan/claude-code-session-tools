"""The package is looked up and checked under one distribution name."""

from __future__ import annotations

import importlib
import json
from unittest.mock import MagicMock, patch

from cc_session_tools.lib.doctor import check_pypi_version

NEW_NAME = "claude-code-session-tools"
OLD_NAME = "cc-session-tools"


def test_distribution_name_constant() -> None:
    import cc_session_tools

    assert cc_session_tools.DISTRIBUTION_NAME == NEW_NAME


def test_version_lookup_uses_new_name() -> None:
    import cc_session_tools

    with patch("importlib.metadata.version", return_value="9.9.9") as mock_version:
        importlib.reload(cc_session_tools)
        assert cc_session_tools.__version__ == "9.9.9"
    mock_version.assert_called_once_with(NEW_NAME)
    importlib.reload(cc_session_tools)


def test_usage_version_lookup_uses_new_name() -> None:
    import claude_code_usage

    with patch("importlib.metadata.version", return_value="9.9.9") as mock_version:
        importlib.reload(claude_code_usage)
        assert claude_code_usage.__version__ == "9.9.9"
    assert NEW_NAME in [c.args[0] for c in mock_version.call_args_list]
    importlib.reload(claude_code_usage)


def test_pypi_check_requests_new_name() -> None:
    response = MagicMock(status_code=200)
    response.json.return_value = json.loads('{"info": {"version": "5.0.0"}}')
    with patch("httpx.get", return_value=response) as mock_get:
        result = check_pypi_version("5.0.0")
    assert mock_get.call_args.args[0] == f"https://pypi.org/pypi/{NEW_NAME}/json"
    assert "up to date" in result.reason


def test_pyproject_names_new_distribution() -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
    assert f'name = "{NEW_NAME}"' in text
    assert f'name = "{OLD_NAME}"' not in text


def test_old_name_appears_only_in_uninstall_and_tag_guidance() -> None:
    """The old name is named only to uninstall the tag-installed 3.x tool (or in the comment that
    explains why); no hint installs it by name."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    files = [
        *(root / "src").rglob("*.py"),
        root / "docs" / "pdata-uuid-migration-runbook.md",
        root / "install-everything.sh",
    ]
    for path in files:
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            stripped = line.replace(NEW_NAME, "")
            if OLD_NAME not in stripped or line.lstrip().startswith("#"):
                continue
            allowed = (
                "uninstall cc-session-tools" in line
                or "^cc-session-tools " in line
                or "old package cc-session-tools" in line
                or "named `cc-session-tools`" in line
                or "never install `cc-session-tools`" in line
                or "install cc-session-tools` with no pin" in line
                or "cc-session-tools` with no pin" in line
                or "package is named" in line
                or "cache/cc-session-tools" in line
            )
            assert allowed, f"{path}:{number}: {line.strip()}"
