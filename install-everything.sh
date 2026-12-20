#!/usr/bin/env bash
# install-everything.sh — first-time install of claude-code-session-tools.
#
# Installs the CLIs, bundled skills, hooks, and the ccl shell function in one
# shot. Idempotent: safe to re-run after an upgrade.
#
# Usage:
#   # Install from PyPI (recommended)
#   bash install-everything.sh
#
#   # Install / reinstall from a local clone
#   bash install-everything.sh --from-source
#
#   # Upgrade in place (same as install for uv)
#   bash install-everything.sh --upgrade
#
# After a successful run, restart your shell (or source ~/.bashrc / ~/.zshrc)
# to pick up the ccl() function.
#
# For FUTURE UPGRADES (once the CLIs are already installed), you only need:
#   uv tool install claude-code-session-tools --upgrade
# ccst syncs its own config on the next command you run.

set -euo pipefail

FROM_SOURCE=0
UPGRADE=0

for arg in "$@"; do
    case "$arg" in
        --from-source) FROM_SOURCE=1 ;;
        --upgrade)     UPGRADE=1 ;;
        --help|-h)
            sed -n '2,20p' "$0" | sed 's/^# \?//'
            exit 0
            ;;
        *) echo "Unknown argument: $arg" >&2; exit 1 ;;
    esac
done

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

step() { echo ""; echo "=== $* ==="; }

# ── Step 1: Install / upgrade CLIs ──────────────────────────────────────────
step "1/3  CLIs"
if command -v uv >/dev/null 2>&1 && uv tool list 2>/dev/null | grep -q '^cc-session-tools '; then
    echo "ERROR: the old package cc-session-tools is installed. It ships the same commands, so the" >&2
    echo "new package cannot be installed beside it. Run these, then re-run this script:" >&2
    echo "  uv tool uninstall cc-session-tools" >&2
    exit 1
fi
if command -v pipx >/dev/null 2>&1 && pipx list --short 2>/dev/null | grep -q '^cc-session-tools '; then
    echo "ERROR: the old package cc-session-tools is installed. Run 'pipx uninstall cc-session-tools'," >&2
    echo "then re-run this script." >&2
    exit 1
fi
if command -v uv >/dev/null 2>&1; then
    if [[ $FROM_SOURCE -eq 1 ]]; then
        echo "Installing from source: $REPO_DIR"
        uv tool install --reinstall "$REPO_DIR"
    else
        uv tool install claude-code-session-tools
    fi
elif command -v pipx >/dev/null 2>&1; then
    if [[ $FROM_SOURCE -eq 1 ]]; then
        pipx install --force "$REPO_DIR"
    elif [[ $UPGRADE -eq 1 ]]; then
        pipx upgrade claude-code-session-tools
    else
        pipx install claude-code-session-tools
    fi
else
    echo "ERROR: neither uv nor pipx found. Install one first:" >&2
    echo "  uv:   https://docs.astral.sh/uv/getting-started/installation/" >&2
    echo "  pipx: https://pipx.pypa.io/stable/installation/" >&2
    exit 1
fi

# ── Step 2: Skills, hooks, shell helpers, CLAUDE.md, scheduled jobs ──────────
step "2/3  Install config"
ccst install-everything --apply

# ── Step 3: Health check ─────────────────────────────────────────────────────
step "3/3  Health check"
doctor_status=0
ccst doctor || doctor_status=$?

# pdata databases still on format 3 (integer ids): the migrate-uuid dry run and a framed
# banner, or nothing when every project is migrated. Advice only - never changes the exit status.
ccst pdata migration-notice || echo "WARNING: could not check pdata migration status" >&2

if [[ $doctor_status -ne 0 ]]; then
    exit "$doctor_status"
fi

echo ""
echo "Done."
echo "Restart your shell (or: source ~/.bashrc  /  source ~/.zshrc)"
echo "to start using 'ccl' and 'ccl --global'."
echo ""
echo "For future upgrades, you only need:"
echo "  uv tool install claude-code-session-tools --upgrade"
echo "  (ccst syncs its own config on the next command you run.)"
