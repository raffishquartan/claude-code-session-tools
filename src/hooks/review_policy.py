"""What happens to a shell command that the security review could not check.

Apart from ``hooks.bash_security_review``, so that the answer is known when that module itself cannot be loaded.
"""
from __future__ import annotations

import os

UNAVAILABLE_ENV_VAR = "CCST_REVIEW_UNAVAILABLE"
UNAVAILABLE_POLICIES = ("ask", "allow", "block")


def unavailable_policy() -> str:
    """``ask``, ``allow`` or ``block``. Anything but a known value means ask; with the gate set to warn only, nothing
    is held back."""
    if os.environ.get("CCST_ENFORCE_8DIGIT", "").strip().lower() == "warn":
        return "allow"
    value = os.environ.get(UNAVAILABLE_ENV_VAR, "").strip().lower()
    return value if value in UNAVAILABLE_POLICIES else "ask"
