"""Claude Code hook: record every Bash / Write / Edit / Agent call and every
subagent stop, independently of Toolshed's own audit log.

Adapted from the 13th State Hierarchy's hooks/observe.py. Toolshed's audit
log only sees calls that go through toolshed.py; this sees what Claude did
directly too, so `via_toolshed: false` on a Bash record shows a command that
bypassed the permission check.

Design rules carried over (each from a measurement in the original project):
  - one file per event: concurrent appends to one log lost records
  - nothing truncated beyond a disk-safety cap
  - exit 0 unconditionally: a failing hook would wedge the tool call it watches

Install / remove with `python toolshed.py hooks install|uninstall` (opt-in).
Records land in <toolshed_root>/logs/observed/.
"""
import datetime
import json
import os
import sys
import time
from pathlib import Path

OBSERVED_DIR = Path(__file__).resolve().parents[1] / "logs" / "observed"
MAX_FIELD = 100_000


def _clip(value):
    return ("" if value is None else str(value))[:MAX_FIELD]


def build(payload):
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    command = _clip(tool_input.get("command"))
    agent_id = payload.get("agent_id")
    return {
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
        "ts_ns": time.time_ns(),
        "event": payload.get("hook_event_name"),
        "tool": payload.get("tool_name"),
        "agent_id": agent_id,
        "agent_type": payload.get("agent_type"),
        "is_subagent": agent_id is not None,  # presence, not truthiness (agent_type can be "")
        "session_id": payload.get("session_id"),
        "cwd": payload.get("cwd"),
        "command": command,
        "file_path": _clip(tool_input.get("file_path")),
        "subagent_type": tool_input.get("subagent_type"),
        "via_toolshed": "toolshed.py" in command if command else None,
    }


def write(record, directory=OBSERVED_DIR):
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{record['ts_ns']:019d}-{os.getpid()}"
    tmp = directory / f".{name}.tmp"
    tmp.write_text(json.dumps(record), encoding="utf-8")
    os.replace(tmp, directory / f"{name}.json")


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if isinstance(payload, dict):
            write(build(payload))
    except Exception:
        pass  # never cost the user a tool call
    return 0


if __name__ == "__main__":
    sys.exit(main())
