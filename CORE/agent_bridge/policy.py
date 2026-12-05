"""Policy modes for the pluggable Agent Bridge.

Policy modes are recorded on each session. They are metadata for future
MCP / CLI / HTTP adapters and do not change the mechanics of the six
workspace actions exposed by the bridge.
"""

from __future__ import annotations

POLICY_MODES = ("workspace_only", "workspace_first", "direct_allowed")
DEFAULT_POLICY_MODE = "workspace_first"


def validate_policy_mode(policy_mode: object) -> str:
    """Return a valid policy mode or raise :class:`ValueError`."""

    if not isinstance(policy_mode, str) or policy_mode not in POLICY_MODES:
        raise ValueError(
            "policy_mode must be one of: " + ", ".join(POLICY_MODES)
        )
    return policy_mode