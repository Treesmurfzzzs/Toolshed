#!/usr/bin/env python3
"""windows_event_log - read Windows event logs (read-only).
See skills/local/windows_event_log.md. The Security log needs an elevated
Toolshed; without it the skill returns ERR_PERMISSION_DENIED."""
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc
import windows_ps as ps

OPS = ("query", "list_logs")
LEVELS = {"critical": 1, "error": 2, "warning": 3, "info": 4, "information": 4, "verbose": 5}
LOG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/()-]{0,127}$")      # e.g. Microsoft-Windows-PowerShell/Operational
PROVIDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/()-]{0,127}$")


def _bounded(req, key, default, low, high):
    try:
        return max(low, min(int(req.get(key) if req.get(key) is not None else default), high))
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")


def _as_list(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def run(req):
    op = req.get("operation")
    if op not in OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use {', '.join(OPS)}")
    if not ps.available():
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "windows_event_log only runs on Windows; "
                                              "use remote_monitor tail_log for Linux logs")
    try:
        if op == "list_logs":
            return _list_logs(req)
        return _query(req)
    except ValueError as e:
        return tc.err(tc.ERR_INVALID_INPUT, str(e))


def _list_logs(req):
    pattern = req.get("pattern") or "*"
    if not re.match(r"^[A-Za-z0-9 ._/()*?-]{1,128}$", pattern):
        return tc.err(tc.ERR_INVALID_INPUT, "pattern may use letters, digits, space . _ / ( ) - * ?")
    data, error = ps.run(
        f"ConvertTo-Json -Compress -InputObject @(Get-WinEvent -ListLog {ps.quote(pattern)} -ErrorAction "
        f"SilentlyContinue | Where-Object {{ $_.RecordCount -gt 0 }} | Sort-Object LogName | Select-Object "
        f"-First 500 @{{n='log';e={{$_.LogName}}}}, @{{n='records';e={{$_.RecordCount}}}}, "
        f"@{{n='last_write';e={{if ($_.LastWriteTime) {{ $_.LastWriteTime.ToString('o') }} }}}})", timeout=120)
    if error:
        return tc.err(tc.ERR_INVALID_INPUT, error["message"].strip() or error["id"])
    return tc.ok(logs=data or [])


def _query(req):
    log = req.get("log") or "System"
    if not isinstance(log, str) or not LOG.match(log):
        return tc.err(tc.ERR_INVALID_INPUT, "log must be a log name such as System, Application or "
                                            "Microsoft-Windows-PowerShell/Operational")
    levels = [str(level).lower() for level in _as_list(req.get("level"))]
    unknown = [level for level in levels if level not in LEVELS]
    if unknown:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown level(s) {unknown}; use {', '.join(sorted(set(LEVELS) - {'information'}))}")
    event_ids = _as_list(req.get("event_id"))
    if len(event_ids) > 20 or not all(isinstance(i, int) and 0 <= i <= 65535 for i in event_ids):
        return tc.err(tc.ERR_INVALID_INPUT, "event_id must be an integer 0-65535 or a list of up to 20")
    provider = req.get("provider")
    if provider is not None and (not isinstance(provider, str) or not PROVIDER.match(provider)):
        return tc.err(tc.ERR_INVALID_INPUT, "provider must be a provider name")
    since_hours = _bounded(req, "since_hours", 24, 1, 24 * 90)
    max_events = _bounded(req, "max_events", 50, 1, 500)
    message_chars = _bounded(req, "message_chars", 1000, 50, 8000)

    fields = [f"LogName = {ps.quote(log)}", f"StartTime = (Get-Date).AddHours(-{since_hours})"]
    if levels:
        fields.append("Level = " + ",".join(str(LEVELS[level]) for level in sorted(set(levels))))
    if event_ids:
        fields.append("Id = " + ",".join(str(i) for i in event_ids))
    if provider:
        fields.append(f"ProviderName = {ps.quote(provider)}")
    script = (
        f"$events = @(); try {{ $events = @(Get-WinEvent -FilterHashtable @{{ {'; '.join(fields)} }} "
        f"-MaxEvents {max_events}) }} catch {{ if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') {{ throw }} }}; "
        f"ConvertTo-Json -Compress -Depth 3 -InputObject @($events | Select-Object "
        f"@{{n='time';e={{$_.TimeCreated.ToString('o')}}}}, @{{n='id';e={{$_.Id}}}}, "
        f"@{{n='level';e={{$_.LevelDisplayName}}}}, @{{n='provider';e={{$_.ProviderName}}}}, "
        f"@{{n='message';e={{ $m = [string]$_.Message; if ($m.Length -gt {message_chars}) {{ $m.Substring(0, {message_chars}) + '...' }} else {{ $m }} }}}})")
    data, error = ps.run(script, timeout=120)
    if error:
        if ps.access_denied(error):
            return tc.err(tc.ERR_PERMISSION_DENIED, f"Windows refused to read {log!r} ({error['message'].strip()}) - "
                                                    f"the Security log needs an elevated Toolshed")
        return tc.err(tc.ERR_INVALID_INPUT, error["message"].strip() or error["id"])
    return tc.ok(log=log, since_hours=since_hours, events=data or [], truncated=len(data or []) >= max_events)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
