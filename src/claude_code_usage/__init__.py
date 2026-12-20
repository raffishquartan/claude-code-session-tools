"""claude-code-usage: analyse Claude Code usage from local session logs."""

from importlib.metadata import PackageNotFoundError, version as _pkg_version

from cc_session_tools import DISTRIBUTION_NAME

try:
    __version__ = _pkg_version(DISTRIBUTION_NAME)
except PackageNotFoundError:
    __version__ = "0.0.0+source"
