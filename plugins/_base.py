"""Shared plumbing for plugins: dispatch, argument checks, readable errors."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "agents" / "runtime") not in sys.path:
    sys.path.insert(0, str(ROOT / "agents" / "runtime"))
import toolshed_runtime as rt  # noqa: E402

HINTS = {
    "ERR_PERMISSION_DENIED": "refused by policy - a role in config/permissions.yaml or the skill's own "
                             "limits (e.g. local.sandbox_roots); change the config, don't work around it",
    "ERR_NOT_IMPLEMENTED": "Toolshed can't do this on this setup yet - a backend or CLI tool is missing",
    "ERR_INVALID_INPUT": "the request was rejected - check the arguments",
    "ERR_TIMEOUT": "it took too long - retry, or pass a larger timeout_sec",
    "ERR_INTERNAL": "the skill crashed - see the message and logs/audit.log.jsonl",
}


class ToolshedError(Exception):
    """A skill call that didn't succeed. str() reads as one plain sentence."""

    def __init__(self, code, message, skill, meta=None):
        self.code, self.message, self.skill, self.meta = code, message, skill, meta or {}
        self.hint = HINTS.get(code, "")
        super().__init__(f"{skill}: {message.strip()} ({self.hint}) [{code}]")


def require(skill, **values):
    """Validate before anything is dispatched (and before anything is audited)."""
    missing = [name for name, value in values.items() if value is None or value == ""]
    if missing:
        raise ToolshedError("ERR_INVALID_INPUT", f"missing {', '.join(missing)}", skill)


def choose(skill, name, value, allowed):
    if value not in allowed:
        raise ToolshedError("ERR_INVALID_INPUT", f"{name} must be one of {', '.join(allowed)}, not {value!r}", skill)


def call(skill, payload, actor=None, untrusted=False):
    """Dispatch a skill; return its result (with `_meta`) or raise ToolshedError."""
    payload = {k: v for k, v in payload.items() if v is not None}
    result = rt.dispatch(skill, payload, actor=actor, untrusted=untrusted)
    if result.get("status") != "ok":
        raise ToolshedError(result.get("error_code", "ERR_INTERNAL"), result.get("message") or "failed",
                            skill, result.get("_meta"))
    return result
