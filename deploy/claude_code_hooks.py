"""Install / remove Toolshed's observation hook in Claude Code user settings
(~/.claude/settings.json). Opt-in only; existing hooks are preserved, a one-
time backup is written first, and only entries pointing at
hooks/toolshed_observe.py are ever added or removed."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TOOLSHED_ROOT", Path(__file__).resolve().parents[1])).resolve()
sys.path.insert(0, str(ROOT / "agents" / "runtime"))
import toolshed_runtime as rt  # noqa: E402

HOOK = ROOT / "hooks" / "toolshed_observe.py"
MARK = "toolshed_observe.py"
EVENTS = {"PreToolUse": "Bash|Write|Edit|Agent|Task", "SubagentStop": None}


def settings_path():
    return Path(os.environ.get("CLAUDE_SETTINGS_FILE", Path.home() / ".claude" / "settings.json"))


def _load():
    path = settings_path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8") or "{}")


def _strip(settings):
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        kept = []
        for group in hooks[event]:
            inner = [h for h in group.get("hooks", []) if MARK not in str(h.get("command", ""))]
            if inner:
                kept.append({**group, "hooks": inner})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def status():
    try:
        settings = _load()
    except json.JSONDecodeError:
        return {"installed": False, "error": f"{settings_path()} isn't valid JSON"}
    text = json.dumps(settings.get("hooks", {}))
    observed = ROOT / "logs" / "observed"
    return {"installed": MARK in text, "settings": str(settings_path()),
            "observations": len(list(observed.glob("*.json"))) if observed.exists() else 0}


def install():
    try:
        settings = _load()
    except json.JSONDecodeError:
        return {"status": "error", "message": f"{settings_path()} isn't valid JSON - fix it first, nothing changed"}
    path = settings_path()
    backup = path.with_name(path.name + ".toolshed-backup")
    if path.exists() and not backup.exists():
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    settings = _strip(settings)
    python = rt.python_exe().replace("\\", "/")
    command = f'"{python}" "{str(HOOK).replace(chr(92), "/")}"'
    hooks = settings.setdefault("hooks", {})
    for event, matcher in EVENTS.items():
        group = {"hooks": [{"type": "command", "command": command}]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)
    rt.tc.atomic_write(path, json.dumps(settings, indent=2))
    return {"status": "ok", "settings": str(path), "backup": str(backup) if backup.exists() else None,
            "note": "restart Claude Code to activate"}


def uninstall():
    try:
        settings = _load()
    except json.JSONDecodeError:
        return {"status": "error", "message": f"{settings_path()} isn't valid JSON - nothing changed"}
    if not settings_path().exists():
        return {"status": "ok", "note": "no settings file"}
    rt.tc.atomic_write(settings_path(), json.dumps(_strip(settings), indent=2))
    return {"status": "ok", "settings": str(settings_path())}
